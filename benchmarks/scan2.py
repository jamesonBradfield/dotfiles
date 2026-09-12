import os
me = os.getpid(); mine = {me}; p = me
for _ in range(8):
    try: ppid = int(open(f'/proc/{p}/stat').read().split()[3])
    except Exception: break
    if ppid <= 1: break
    mine.add(ppid); p = ppid
pats = ['llama-server', 'lightrag-server', 'lr-ab4', 'lr-leg', 'llmbench']
for pid in sorted(os.listdir('/proc'), key=lambda x: int(x) if x.isdigit() else 0):
    if not pid.isdigit(): continue
    i = int(pid)
    if i in mine: continue
    try:
        cmd = open(f'/proc/{i}/cmdline','rb').read().replace(b'\0', b' ').decode().strip()
        rss = int(open(f'/proc/{i}/statm').read().split()[1]) * 4096 // 1048576
    except Exception: continue
    if not cmd: continue
    if any(p in cmd for p in pats):
        print(f"{i:5d} | {rss:5d}MB | {cmd[:110]}")
