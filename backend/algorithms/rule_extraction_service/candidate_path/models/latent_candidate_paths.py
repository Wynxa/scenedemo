"""Independent QKV potentials and exact hop-bounded DAG marginalization."""
import math
import torch
from torch import nn


def marginalize(node,edge,start_score,stop_score,compose,starts,stops,multiword,
                max_hops=6,mode='mean',hop_penalty=0.,single_penalty=0.):
    # node [B,T,N], edge [B,T,N,N]. All structural masks are bool.
    compose,starts,stops,multiword = [x.bool() for x in (compose,starts,stops,multiword)]
    if single_penalty:
        raise ValueError('Use posterior single-chain regularization; single_penalty must be zero')
    neg = -1e4
    alpha = (start_score+node-hop_penalty).masked_fill(~starts[:,None,:],neg)
    reachable=starts
    score_moment=alpha
    single = alpha.masked_fill(~multiword.logical_not()[:,None,:],neg)
    single_reach = starts & ~multiword
    maximum=alpha
    count=alpha.new_zeros(starts.shape).masked_fill(~starts,neg)
    finals=[];moments=[];single_final=[];maximum_final=[];counts=[];hops=[]
    for hop in range(1,max_hops+1):
        ending=reachable & stops
        finals.append((alpha+stop_score).masked_fill(~ending[:,None,:],neg))
        moments.append(score_moment+stop_score)
        single_final.append((single+stop_score-single_penalty).masked_fill(~(single_reach&stops)[:,None,:],neg))
        maximum_final.append((maximum+stop_score).masked_fill(~ending[:,None,:],neg))
        counts.append(count.masked_fill(~ending,neg))
        hops.append(hop)
        if hop==max_hops:break
        allowed=compose & reachable[:,:,None]
        nxt=allowed.any(1)
        proposals=(alpha[:,:,:,None]+edge+node[:,:,None,:]-hop_penalty).masked_fill(~allowed[:,None,:,:],neg)
        alpha=torch.logsumexp(proposals,dim=2).masked_fill(~nxt[:,None,:],neg)
        # Conditional predecessor posterior includes cumulative alpha, so the
        # first moment below is an exact path expectation, not edge-local entropy.
        prob=torch.softmax(proposals,dim=2)*allowed[:,None,:,:].to(node.dtype)
        score_moment=(prob*(score_moment[:,:,:,None]+edge+node[:,:,None,:]-hop_penalty)).sum(2)
        maximum=(maximum[:,:,:,None]+edge+node[:,:,None,:]-hop_penalty).masked_fill(~allowed[:,None,:,:],neg).max(2)[0]
        count=torch.logsumexp((count[:,:,None].expand_as(compose.to(node.dtype))).masked_fill(~allowed,neg),dim=1).masked_fill(~nxt,neg)
        single_allowed=compose & single_reach[:,:,None] & ~multiword[:,None,:]
        single_reach=single_allowed.any(1)
        single=torch.logsumexp((single[:,:,:,None]+edge+node[:,:,None,:]-hop_penalty).masked_fill(~single_allowed[:,None,:,:],neg),dim=2).masked_fill(~single_reach[:,None,:],neg)
        reachable=nxt
    values=torch.stack(finals,dim=-1)  # [B,T,N,hop]
    raw=torch.logsumexp(values.flatten(2),dim=-1)
    log_count=torch.logsumexp(torch.stack(counts,dim=-1).flatten(1),dim=-1)
    all_single=torch.logsumexp(torch.stack(single_final,dim=-1).flatten(2),dim=-1)
    available=(log_count>neg/2)
    best=torch.stack(maximum_final,dim=-1).flatten(2).max(-1)[0]
    weights=torch.softmax(values.flatten(2),dim=-1).view_as(values)
    expected_score=(weights*torch.stack(moments,dim=-1)).sum((2,3))
    expected_hops=(weights*node.new_tensor(hops).view(1,1,1,-1)).sum((2,3))
    score=best if mode=='max' else raw if mode=='sum' else raw-log_count[:,None]
    neutral=torch.zeros_like(score)
    return dict(score=torch.where(available[:,None],score,neutral),has_path=available,
                log_count=torch.where(available,log_count,torch.zeros_like(log_count)),
                single_mass=torch.where(available[:,None],(all_single-raw).exp().clamp(max=1.),neutral),
                entropy=torch.where(available[:,None],(raw-expected_score).clamp(min=0.),neutral),
                expected_hops=torch.where(available[:,None],expected_hops,neutral),
                best_posterior=torch.where(available[:,None],(best-raw).exp().clamp(max=1.),neutral))


class PathPotentials(nn.Module):
    def __init__(self,hidden,lexical_size,num_types,size=128,heads=4,relation_size=32,
                 dropout=.1,feature_mode='full',query_mode='normal'):
        super().__init__()
        if size%heads:raise ValueError('path size must be divisible by heads')
        self.heads,self.size,self.feature_mode,self.query_mode=heads,size,feature_mode,query_mode
        self.types=nn.Embedding(num_types,size)
        self.query=nn.Linear(hidden,size)
        self.semantic=nn.Linear(lexical_size+hidden,size)
        self.geometry=nn.Linear(5,size)
        self.fusion=nn.Linear(size,size)
        self.key=nn.Linear(size,size);self.value=nn.Linear(size,size)
        self.relation=nn.Linear(5,relation_size,bias=False)
        self.edge_key=nn.Linear(size*2+relation_size+1,size)
        self.edge_value=nn.Linear(size*2+relation_size+1,size)
        self.node_out=nn.Linear(size,1);self.edge_out=nn.Linear(size,1)
        self.start_out=nn.Linear(size,1);self.stop_out=nn.Linear(size,1)
        self.competition_out=nn.Linear(size,1)
        self.dropout=nn.Dropout(dropout)

    def forward(self,query,semantic,geometry,relations,compose,competition,starts,stops,multiword,
                max_hops,mode,hop_penalty):
        if self.query_mode=='fixed':query=torch.zeros_like(query)
        elif self.query_mode=='shuffle':query=query.flip(0)
        q=self.query(query)[:,None,:]+self.types.weight[None,:,:]
        lexical=self.semantic(semantic)
        structure=self.geometry(geometry)
        if self.feature_mode=='geometry_only':lexical=torch.zeros_like(lexical)
        if self.feature_mode=='lexical_only':structure=torch.zeros_like(structure)
        gate=torch.sigmoid(self.fusion(q.mean(1)))[:,None,:]
        nodes=self.dropout(torch.tanh(gate*lexical+(1-gate)*structure))
        n=nodes.size(1)
        keys=self.key(nodes).view(nodes.size(0),n,self.heads,-1)
        values=self.value(nodes).view_as(keys)
        qh=q.view(q.size(0),q.size(1),self.heads,-1)
        compatibility=(qh[:,:,None,:,:]*keys[:,None,:,:,:]).sum(-1)/math.sqrt(self.size/self.heads)
        if self.query_mode=='uniform':compatibility=torch.zeros_like(compatibility)
        conditioned=(torch.sigmoid(compatibility)[...,None]*values[:,None,:,:,:]).flatten(-2)
        rel=self.relation(relations if self.feature_mode!='lexical_only' else torch.zeros_like(relations))
        extension=geometry[:,:,None,1]-geometry[:,None,:,1]
        if self.feature_mode=='lexical_only':extension=torch.zeros_like(extension)
        edge_input=torch.cat((nodes[:,:,None,:].expand(-1,-1,n,-1),
                              nodes[:,None,:,:].expand(-1,n,-1,-1),rel,extension[:,:,:,None]),dim=-1)
        ek=self.edge_key(edge_input).view(nodes.size(0),n,n,self.heads,-1)
        ev=self.edge_value(edge_input).view_as(ek)
        ec=(qh[:,:,None,None,:,:]*ek[:,None,:,:,:,:]).sum(-1)/math.sqrt(self.size/self.heads)
        if self.query_mode=='uniform':ec=torch.zeros_like(ec)
        edges=(torch.sigmoid(ec)[...,None]*ev[:,None,:,:,:,:]).flatten(-2)
        edge=self.edge_out(edges).squeeze(-1)
        conflict=torch.nn.functional.softplus(self.competition_out(edges).squeeze(-1))
        penalty=(conflict*competition[:,None,:,:].to(edge.dtype)).sum(-1)/competition.sum(-1).clamp(min=1)[:,None,:]
        node=self.node_out(conditioned).squeeze(-1)-penalty
        start_score=self.start_out(conditioned).squeeze(-1)
        stop_score=self.stop_out(conditioned).squeeze(-1)
        result=marginalize(node,edge,start_score,stop_score,compose,starts,stops,multiword,max_hops,mode,hop_penalty)
        result.update(node=node,edge=edge,start_score=start_score,stop_score=stop_score)
        return result


def best_path(plan,node,edge,start_score,stop_score,max_hops,hop_penalty=0.):
    """Detached Viterbi trace for post-hoc reporting; no labels used here."""
    scores={};paths={};best=float('-inf');chosen=[]
    for hop in range(1,max_hops+1):
        for j in range(len(plan['nodes'])):
            proposals=[]
            if hop==1 and plan['starts'][j]:proposals.append((start_score[j]+node[j]-hop_penalty,[j]))
            if hop>1:
                for a,b in plan['edges']:
                    if b==j and (hop-1,a) in scores:
                        proposals.append((scores[hop-1,a]+edge[a][j]+node[j]-hop_penalty,paths[hop-1,a]+[j]))
            if not proposals:continue
            value,path=max(proposals,key=lambda x:x[0]);scores[hop,j]=value;paths[hop,j]=path
            if plan['stops'][j] and value+stop_score[j]>best:best=value+stop_score[j];chosen=path
    return [plan['nodes'][i] for i in chosen]
