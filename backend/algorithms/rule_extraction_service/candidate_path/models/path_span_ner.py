"""Complete candidate-path span NER; no GAT and no gold inference filtering."""
import math
import torch
from torch import nn
from torch.nn import functional as F
from models.semi_markov_ner import BertSemiMarkovNer
from models.latent_candidate_paths import PathPotentials
from processors.path_graph import span_plan


class TypedSpanCRF(nn.Module):
    """Exact outer CRF over all typed, non-overlapping spans and zero-score skips."""
    def __init__(self,num_types):
        super().__init__();self.num_types=num_types
        self.transition=nn.Parameter(torch.zeros(num_types+2,num_types+2))

    def partition(self,scores,valid,lengths):
        scores=scores.float();t=self.transition.float();batch,n,width,types=scores.shape
        initial=scores.new_full((batch,types+1),-1e4)
        initial[:,types]=0.;alpha=[initial]
        for end in range(1,n+1):
            count=min(width,end)
            indices=torch.arange(count,device=scores.device)
            previous=torch.stack([alpha[end-k] for k in range(1,count+1)],dim=1)
            proposals=torch.logsumexp(previous[:,:,:,None]+t[:types+1,:types][None,None,:,:],dim=2)
            proposals=proposals+scores[:,end-indices-1,indices,:]
            proposals=proposals.masked_fill(~valid[:,end-indices-1,indices,None],-1e4)
            entities=torch.logsumexp(proposals,dim=1)
            alpha.append(torch.cat((torch.logaddexp(alpha[-1][:,:types],entities),alpha[-1][:,types:]),dim=-1))
        final=torch.stack(alpha,dim=1)[torch.arange(batch,device=scores.device),lengths]
        return torch.logsumexp(final+t[:types+1,types+1][None,:],dim=-1)

    def loss(self,scores,valid,lengths,entities):
        gold=[];t=self.transition.float()
        sentence_lengths=lengths.detach().cpu().tolist()
        for b,items in enumerate(entities):
            value=scores[b].sum()*0.;previous=self.num_types;last=-1
            for s,e,label in sorted(items):
                if s<=last or not 0<=s<=e<sentence_lengths[b] or e-s>=scores.size(2):
                    raise ValueError('Gold outside flat span space')
                label=label-1
                value=value+scores[b,s,e-s,label].float()+t[previous,label]
                previous=label;last=e
            gold.append(value+t[previous,self.num_types+1])
        return (self.partition(scores,valid,lengths)-torch.stack(gold)).mean()

    @torch.no_grad()
    def decode(self,scores,valid,lengths):
        values=scores.float().cpu().tolist();masks=valid.cpu().tolist();t=self.transition.float().cpu().tolist()
        types=self.num_types;outputs=[]
        for b,length in enumerate(lengths):
            length=int(length);dp=[[float('-inf')]*(types+1) for _ in range(length+1)]
            back=[[None]*(types+1) for _ in range(length+1)];dp[0][types]=0.
            for end in range(1,length+1):
                dp[end]=list(dp[end-1]);back[end]=[('skip',) for _ in range(types+1)]
                for width in range(1,min(scores.size(2),end)+1):
                    start=end-width
                    if not masks[b][start][width-1]:continue
                    for label in range(types):
                        previous=max(range(types+1),key=lambda p:dp[start][p]+t[p][label])
                        v=dp[start][previous]+t[previous][label]+values[b][start][width-1][label]
                        if v>dp[end][label]:dp[end][label]=v;back[end][label]=('span',start,previous)
            state=max(range(types+1),key=lambda p:dp[length][p]+t[p][types+1])
            pos=length;items=[]
            while pos:
                action=back[pos][state]
                if action[0]=='skip':pos-=1;continue
                items.append((action[1],pos-1,state+1));pos,state=action[1],action[2]
            outputs.append(list(reversed(items)))
        return outputs


class CandidatePathNer(BertSemiMarkovNer):
    def __init__(self,bert,num_types,word_embedding,max_span_length=16,path_size=128,
                 path_heads=4,relation_size=32,max_path_nodes=6,path_mode='mean',
                 graph_weight=.2,path_loss_weight=.1,posterior_weight=0.,
                 local_weight=.2,dropout=.1,shallow_layer=1,feature_mode='full',
                 query_mode='normal',graph_mode='qkv',path_chunk=32,hop_penalty=0.,
                 checkpoint_paths=True,posterior_kind='single',entropy_floor=.5,
                 local_loss_source='fused',gap_loss_weight=0.,gap_margin=1.,gap_topk=1):
        super().__init__(bert,num_types,max_span_length,dropout=dropout,backend='batched')
        del self.span_global
        hidden=bert.config.hidden_size
        self.word_embeddings=nn.Embedding.from_pretrained(word_embedding.float(),freeze=False)
        self.node_context=nn.Linear(hidden*5,hidden)
        self.span_query=nn.Linear(hidden*3,hidden)
        self.potentials=PathPotentials(hidden,word_embedding.size(1),num_types,path_size,
                                      path_heads,relation_size,dropout,feature_mode,query_mode)
        self.scorer=nn.Linear(hidden,num_types+1)
        self.graph_local_scale=nn.Parameter(torch.ones(num_types)*graph_weight)
        self.graph_available=nn.Parameter(torch.zeros(num_types))
        self.crf=TypedSpanCRF(num_types)
        self.max_path_nodes,self.path_mode,self.graph_weight=max_path_nodes,path_mode,graph_weight
        self.path_loss_weight,self.posterior_weight,self.local_weight=path_loss_weight,posterior_weight,local_weight
        self.shallow_layer,self.graph_mode,self.path_chunk=shallow_layer,graph_mode,path_chunk
        self.hop_penalty,self.checkpoint_paths=hop_penalty,checkpoint_paths
        self.posterior_kind,self.entropy_floor=posterior_kind,entropy_floor
        if local_loss_source not in ('fused','raw'):
            raise ValueError('local_loss_source must be fused or raw')
        self.local_loss_source=local_loss_source
        if not math.isfinite(gap_loss_weight) or gap_loss_weight<0:
            raise ValueError('gap_loss_weight must be finite and nonnegative')
        if not math.isfinite(gap_margin) or gap_margin<0 or gap_topk<1:
            raise ValueError('gap_margin must be finite/nonnegative and gap_topk positive')
        self.gap_loss_weight,self.gap_margin,self.gap_topk=gap_loss_weight,gap_margin,gap_topk
        if graph_mode == 'none':
            # Retain initialization order/checkpoint keys, but exclude dormant
            # graph parameters from optimization and avoid lexical computation.
            for module in (self.word_embeddings,self.node_context,self.span_query,self.potentials):
                for parameter in module.parameters():parameter.requires_grad_(False)
            self.graph_local_scale.requires_grad_(False)
            self.graph_available.requires_grad_(False)
        if max_path_nodes<4:raise ValueError('At least four path nodes required')
        if graph_weight<=0 and graph_mode!='none':raise ValueError('Graph score must have nonzero fixed weight')
        if not 0<=shallow_layer<=bert.config.num_hidden_layers:raise ValueError('Invalid shallow layer')

    def score(self,input_ids,attention_mask,lengths,graphs,word_ids,trace_paths=False):
        output=self.bert(input_ids=input_ids,attention_mask=attention_mask,output_hidden_states=True)
        final=output[0]
        states=output.hidden_states if hasattr(output,'hidden_states') else output[2]
        shallow=states[self.shallow_layer]
        # Spans and topology are always produced without entity labels.
        if max(lengths)==0:
            rep=final.new_zeros((len(lengths),1,1,final.size(-1)))
            valid=torch.zeros((len(lengths),1,1),device=final.device,dtype=torch.bool)
            lens=torch.tensor(lengths,device=final.device,dtype=torch.long)
        else:rep,_,valid,lens=self._span_batch(final,lengths,[[] for _ in lengths])
        # Keep fused logits, path posterior and the outer DP in FP32 under AMP.
        local=self.scorer(rep).float()
        graph_scores=local.new_zeros(local.shape[:-1]+(self.num_types,))
        stats={k:torch.zeros_like(graph_scores) for k in ('single_mass','entropy','expected_hops','best_posterior')}
        available=valid.new_zeros(valid.shape);log_count=local.new_zeros(valid.shape)
        unbounded=valid.new_zeros(valid.shape);jobs=[];traces={}
        semantics=[]
        for b,graph in enumerate(graphs):
            if self.graph_mode=='none':continue
            n=len(graph['nodes']);features=[]
            for node in graph['nodes']:
                s,e=node['start']+1,node['end']+1
                features.append(torch.cat((shallow[b,s:e+1].mean(0),shallow[b,s],shallow[b,e],
                                          shallow[b,s-1],shallow[b,e+1]),dim=-1))
            if n:
                context=self.node_context(torch.stack(features))
                ids=torch.tensor(word_ids[b],device=local.device,dtype=torch.long)
                semantics.append(torch.cat((self.word_embeddings(ids),context),dim=-1))
            else:semantics.append(local.new_zeros((0,self.word_embeddings.embedding_dim+shallow.size(-1))))
            for s in range(lengths[b]):
                for w in range(min(self.max_span_length,lengths[b]-s)):
                    plan=span_plan(graph,s,s+w,self.max_path_nodes)
                    unbounded[b,s,w]=plan['unbounded_path']
                    if plan['has_path']:jobs.append((b,s,w,plan))
        for offset in range(0,len(jobs),self.path_chunk):
            chunk=jobs[offset:offset+self.path_chunk];n=max(len(p['nodes']) for _,_,_,p in chunk)
            queries=[];semantic=[];geo=[]
            relations=local.new_zeros((len(chunk),n,n,5));compose=torch.zeros((len(chunk),n,n),device=local.device,dtype=torch.bool)
            competition=torch.zeros_like(compose);starts=torch.zeros((len(chunk),n),device=local.device,dtype=torch.bool)
            stops=torch.zeros_like(starts);multi=torch.zeros_like(starts)
            for j,(b,s,w,p) in enumerate(chunk):
                queries.append(self.span_query(torch.cat((rep[b,s,w],shallow[b,s],shallow[b,s+w+2]),dim=-1)))
                selected=semantics[b][p['indices']]
                semantic.append(F.pad(selected,(0,0,0,n-selected.size(0))))
                geometry=local.new_tensor([[(x['start']-s)/(w+1),(x['end']-s-w)/(w+1),
                    (x['end']-x['start']+1)/(w+1),x['start']/max(lengths[b],1),x['end']/max(lengths[b],1)] for x in p['nodes']])
                geo.append(F.pad(geometry,(0,0,0,n-geometry.size(0))))
                for a,t,f in p['relations']:relations[j,a,t]=local.new_tensor(f)
                for a,t in p['edges']:compose[j,a,t]=True
                for a,t in p['competition']:competition[j,a,t]=True
                m=len(p['nodes']);starts[j,:m]=torch.tensor(p['starts'],device=local.device)
                stops[j,:m]=torch.tensor(p['stops'],device=local.device)
                multi[j,:m]=torch.tensor([x['end']>x['start'] for x in p['nodes']],device=local.device)
            args=(torch.stack(queries),torch.stack(semantic),torch.stack(geo),relations,compose,competition,starts,stops,multi)
            def calculate(*inputs):
                # Path semiring stays FP32 under CUDA AMP (also torch 1.8).
                with torch.cuda.amp.autocast(enabled=False):
                    converted=tuple(x.float() if i<4 else x for i,x in enumerate(inputs))
                    result=self.potentials(*converted,self.max_path_nodes,self.path_mode,self.hop_penalty)
                return tuple(result[k] for k in ('score','log_count','single_mass','entropy','expected_hops','best_posterior'))
            if self.training and self.checkpoint_paths:
                from torch.utils.checkpoint import checkpoint
                results=checkpoint(calculate,*args)
            else:results=calculate(*args)
            if trace_paths:
                with torch.no_grad(),torch.cuda.amp.autocast(enabled=False):
                    details=self.potentials(*(x.float() if i<4 else x for i,x in enumerate(args)),
                        self.max_path_nodes,self.path_mode,self.hop_penalty)
                detached={k:details[k].detach().cpu().tolist() for k in ('node','edge','start_score','stop_score')}
                for j,(b,s,w,p) in enumerate(chunk):
                    traces[b,s,w]=(p,{k:v[j] for k,v in detached.items()})
            for j,(b,s,w,p) in enumerate(chunk):
                graph_scores[b,s,w]=results[0][j];log_count[b,s,w]=results[1][j];available[b,s,w]=True
                for k,value in zip(stats,results[2:]):stats[k][b,s,w]=value[j]
        entity_local=local[...,1:]+graph_scores*self.graph_local_scale.clamp(min=.01)+available[:,:,:,None]*self.graph_available
        fused_local=torch.cat((local[...,:1],entity_local),dim=-1)
        # Entity vs NONE log-odds prevents a free positive intercept per fragment.
        joint=(local[...,1:]-local[...,:1])+self.graph_weight*graph_scores+available[:,:,:,None]*self.graph_available
        return dict(local=fused_local,raw_local=local,joint=joint,graph=graph_scores,valid=valid,lengths=lens,
                    has_path=available,unbounded_path=unbounded,log_count=log_count,traces=traces,**stats)

    def no_path_gap_loss(self,output,entities,positive_host,available):
        """Train-only competition on existing scores; never create extra paths.

        Hard negatives are overlapping reachable non-gold spans, across ALL
        entity types. This is a local margin surrogate, not a CRF sequence score.
        """
        scores=output['joint'];valid=output['valid'].detach().cpu()
        starts=torch.arange(scores.size(1))[:,None]
        ends=starts+torch.arange(scores.size(2))[None,:]
        eligible=available&valid&~positive_host
        terms=[];gaps=[];gold_count=supervised_count=negative_count=0
        for b,items in enumerate(entities):
            for s,e,t in items:
                if bool(available[b,s,e-s]):continue
                gold_count+=1
                indices=torch.nonzero(eligible[b]&(starts<=e)&(ends>=s),as_tuple=False)
                if not indices.numel():continue
                indices=indices.to(scores.device)
                competitors=scores[b,indices[:,0],indices[:,1],:].reshape(-1)
                hardest=torch.topk(competitors,min(self.gap_topk,competitors.numel())).values
                delta=self.gap_margin+hardest-scores[b,s,e-s,t-1]
                terms.append(F.softplus(delta).mean());gaps.append(delta.detach())
                supervised_count+=1;negative_count+=hardest.numel()
        loss=torch.stack(terms).mean() if terms else scores.sum()*0.
        violations=int((torch.cat(gaps)>0).sum().cpu()) if gaps else 0
        return loss,dict(gap_no_path_gold_count=gold_count,gap_supervised_count=supervised_count,
                         gap_negative_count=negative_count,gap_margin_violation_count=violations)

    def losses(self,output,entities,graphs):
        # CE source is configurable; the optional gap term leaves CRF/path loss intact.
        local=output['raw_local'] if self.local_loss_source=='raw' else output['local']
        targets=torch.zeros_like(output['valid'],dtype=torch.long)
        for b,items in enumerate(entities):
            for s,e,t in items:
                if e-s>=targets.size(2):raise ValueError('Gold exceeds span cap')
                targets[b,s,e-s]=t
        crf=self.crf.loss(output['joint'],output['valid'],output['lengths'],entities)
        ce=F.cross_entropy(local.reshape(-1,local.size(-1)),targets.reshape(-1),reduction='none').view_as(targets)
        positive=targets.gt(0)&output['valid'];negative=targets.eq(0)&output['valid']
        # Stratified negatives: boundary-sharing/crossing vs ordinary background.
        hard=torch.zeros_like(negative,device='cpu')
        lengths=output['lengths'].detach().cpu().tolist()
        for b,items in enumerate(entities):
            for s in range(lengths[b]):
                for w in range(min(targets.size(2),lengths[b]-s)):
                    hard[b,s,w]=any(s<=e and a<=s+w for a,e,_ in items)
        hard=hard.to(negative.device)
        masks=(positive,negative&hard,negative&~hard)
        local_loss=sum((ce*m.to(ce.dtype)).sum()/m.sum().clamp(min=1) for m in masks)/3.
        path_terms=[];posterior=[];loss_groups={}
        available=output['has_path'].detach().cpu();positive_host=positive.detach().cpu()
        counts=output['log_count'].detach().cpu()
        for b,items in enumerate(entities):
            for s,e,t in items:
                w=e-s
                if not bool(available[b,s,w]):continue
                # Structured contrast of entire compatible path sets, never a unique gold chain.
                negatives=[]
                for a in range(max(0,s-2),min(lengths[b],s+3)):
                    for z in range(max(a,e-2),min(lengths[b],e+3)):
                        if (a,z)==(s,e) or z-a>=targets.size(2):continue
                        if bool(available[b,a,z-a]) and not bool(positive_host[b,a,z-a]):
                            negatives.append(output['graph'][b,a,z-a,t-1])
                if negatives:
                    positive_score=output['graph'][b,s,w,t-1]
                    term=torch.logsumexp(torch.stack([positive_score]+negatives),0)-positive_score
                    exact=any(n['start']==s and n['end']==e for n in graphs[b]['nodes'])
                    group=('Exact_multi' if float(counts[b,s,w])>1e-6 else 'Exact_single') if exact else 'Composable'
                    group += '_'+('short' if w<2 else '3_4' if w<4 else 'long')
                    loss_groups.setdefault(group,[]).append(term)
                    path_terms.append(term)
                posterior.append(output['single_mass'][b,s,w,t-1] if self.posterior_kind=='single'
                    else F.relu(self.entropy_floor-output['entropy'][b,s,w,t-1]))
        zero=local.sum()*0.
        path_loss=torch.stack([torch.stack(v).mean() for v in loss_groups.values()]).mean() if loss_groups else zero
        posterior_loss=torch.stack(posterior).mean() if posterior else zero
        joint_loss=crf+self.local_weight*local_loss
        gap_loss=zero;gap_stats=dict(gap_no_path_gold_count=0,gap_supervised_count=0,
                                   gap_negative_count=0,gap_margin_violation_count=0)
        if self.gap_loss_weight>0:
            gap_loss,gap_stats=self.no_path_gap_loss(output,entities,positive_host,available)
        return joint_loss+self.path_loss_weight*path_loss+self.posterior_weight*posterior_loss+self.gap_loss_weight*gap_loss,dict(
            joint_loss=joint_loss,crf_loss=crf,local_loss=local_loss,path_loss=path_loss,
            posterior_loss=posterior_loss,path_supervised_count=len(path_terms),gap_loss=gap_loss,**gap_stats)

    def forward(self,input_ids,attention_mask,lengths,graphs,word_ids,entities=None,trace_paths=False):
        output=self.score(input_ids,attention_mask,lengths,graphs,word_ids,trace_paths)
        if entities is None:return output
        loss,components=self.losses(output,entities,graphs)
        return loss,components,output
