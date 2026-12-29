def evidence(d):
    names=[[],[],[],[]]
    for k,u,v,t in d:
        if bool(u)!=bool(v):
            names[(0 if t else 2)+int(bool(v)==bool(t))].append(k)
    return [sorted(g) for g in names]
