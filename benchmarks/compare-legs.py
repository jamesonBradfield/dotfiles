import xml.etree.ElementTree as ET
ns = {'g': 'http://graphml.graphdrawing.org/xmlns'}

def load(path):
    r = ET.parse(path).getroot()
    ents = {}
    for n in r.findall('.//g:node', ns):
        d = {x.get('key'): (x.text or '') for x in n.findall('g:data', ns)}
        name = d.get('d0', '')
        ents[name] = {'type': d.get('d1', ''), 'desc': (d.get('d2') or d.get('d3') or '')}
    edges = []
    for e in r.findall('.//g:edge', ns):
        d = {x.get('key'): (x.text or '') for x in e.findall('g:data', ns)}
        edges.append(d)
    return ents, edges

tiel, t_edges = load('/home/jamesontb/lr-legs/tiel/graph_chunk_entity_relation.graphml')
gpt, g_edges = load('/home/jamesontb/lr-legs/gptoss20b/graph_chunk_entity_relation.graphml')

print(f"Tiel:     {len(tiel)} entities / {len(t_edges)} edges")
print(f"gpt-oss:  {len(gpt)} entities / {len(g_edges)} edges")
shared = sorted(set(tiel) & set(gpt))
print(f"shared entity names: {len(shared)}\n")

pick = [s for s in shared if s.lower() in ('undoredo', 'object', 'max_steps', 'create_action', 'gpu particles 2d', 'gpuparticles2d')][:4]
if not pick:
    pick = shared[:4]
for name in pick:
    print(f"=== {name}")
    print(f"  TIEL:    [{tiel[name]['type']}] {tiel[name]['desc'][:200]}")
    print(f"  GPT-OSS: [{gpt[name]['type']}] {gpt[name]['desc'][:200]}")
    print()
