"""Gold-free topology and bounded local DAG plans, inclusive character offsets."""
from processors.span_relations import relation_flags


def build_graph(tokens, trie, max_word_num=3, character_count=None):
    if max_word_num != 3:
        raise ValueError('Stage-one path experiments keep max_word_num=3')
    visible = [[] for _ in tokens]
    for start in range(len(tokens)):
        for word in trie.enumerateMatch(tokens[start:start+trie.max_depth]):
            node = dict(word=word,start=start,end=start+len(word)-1)
            for position in range(start,node['end']+1):
                visible[position].append(node)
    limit = len(tokens) if character_count is None else character_count
    kept = {}
    for items in visible[:limit]:
        for node in items[:max_word_num]:
            if node['end'] < limit:
                kept[(node['word'],node['start'],node['end'])] = node
    nodes = sorted(kept.values(),key=lambda x:(x['end'],x['start'],x['word']))
    relation,compose,competition = [],[],[]
    for i,a in enumerate(nodes):
        for j,b in enumerate(nodes):
            if i==j:continue
            flags = [bool(x) for x in relation_flags(a['start'],a['end'],b['start'],b['end'])]
            expand = b['start']>a['start'] and b['start']<=a['end']+1 and b['end']>a['end']
            reverse_expand = a['start']>b['start'] and a['start']<=b['end']+1 and a['end']>b['end']
            if any(flags):relation.append((i,j,flags))
            if expand:compose.append((i,j))
            if any(flags[:3]) or (flags[3] and not (expand or reverse_expand)):
                competition.append((i,j))
    return dict(nodes=nodes,relations=relation,compose=compose,competition=competition)


def span_plan(graph,start,end,max_nodes):
    """No label-dependent pruning; budgets restrict hops, never node retention."""
    selected = [i for i,n in enumerate(graph['nodes']) if start<=n['start'] and n['end']<=end]
    mapping = {old:new for new,old in enumerate(selected)}
    edges = [(mapping[a],mapping[b]) for a,b in graph['compose'] if a in mapping and b in mapping]
    nodes = [graph['nodes'][i] for i in selected]
    starts = [n['start']==start for n in nodes]
    stops = [n['end']==end for n in nodes]
    reachable = list(starts)
    budget_reachable = any(a and b for a,b in zip(reachable,stops))
    for _ in range(1,max_nodes):
        nxt = [False]*len(nodes)
        for a,b in edges:nxt[b] = nxt[b] or reachable[a]
        reachable=nxt
        budget_reachable = budget_reachable or any(a and b for a,b in zip(reachable,stops))
    unbounded=list(starts)
    for b in range(len(nodes)):
        unbounded[b] = unbounded[b] or any(unbounded[a] for a,t in edges if t==b)
    return dict(indices=selected,nodes=nodes,edges=edges,starts=starts,stops=stops,
                has_path=budget_reachable,unbounded_path=any(a and b for a,b in zip(unbounded,stops)),
                relations=[(mapping[a],mapping[b],f) for a,b,f in graph['relations'] if a in mapping and b in mapping],
                competition=[(mapping[a],mapping[b]) for a,b in graph['competition'] if a in mapping and b in mapping])
