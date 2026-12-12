import numpy as np, subprocess, sys, polso_studio as ps, polso_ml as ml, models as M
S=[s for s in ps.all_sessions() if s['ok']]
T=ml.load_twin(); worst={}; nwin=0; tdiff=[]
for s in S:
    sid=s['meta']['session_id']; d=ml.load_rows(s['folder'])
    newf=np.r_[1,(np.diff(d['pms_good'])>0).astype(int)]
    before=(d['state']=='before').astype(int)
    rows=np.column_stack([d['step'],d['gas_r_ohm'],d['gas_valid'],d['t_c'],d['rh_pct'],d['mq_mv'],d['mq_ok'],newf,
        d['pm1_cf1'],d['pm25_cf1'],d['pm10_cf1'],d['n03'],d['n05'],d['n10'],d['n25'],d['n50'],d['n100'],np.zeros(d['n']),before])
    fn=f"/home/claude/fw/par/{sid}.txt"; np.savetxt(fn,rows,fmt="%.6g")
    r=subprocess.run(["/home/claude/fw/host/harness",fn,fn+".out"],capture_output=True,text=True)
    C=np.loadtxt(fn+".out",ndmin=2)
    # python, board-exact (with new-frame pm_ok)
    rr,gok,pok,mq_ln=M.replay_board(d)
    dd=dict(d); dd['t_c']=d['t_c_corr']; dd['rh_pct']=d['rh_corr']
    for row in C:
        a=int(row[0])-59
        if a<0: continue
        f=ml.window_features(dd,rr,gok,pok,a)
        x=mq_ln[a:a+60]; k=np.arange(60); mqf=[x.mean(),((k-k.mean())*(x-x.mean())).sum()/((k-k.mean())**2).sum()*60]
        xs=(f-T['mu'])*T['isd']*T['s0']; q0=np.clip(np.sign(xs)*np.floor(np.abs(xs)+.5),-127,127).astype(np.int64)
        rq=lambda acc,m,sh: np.minimum((np.maximum(acc,0)*int(m)+(1<<(sh-1)))>>sh,127)
        h1=rq(q0@T['W1'].T.astype(np.int64)+T['B1'].astype(np.int64),T['m1'],T['sh1']); h2=rq(h1@T['W2'].T.astype(np.int64)+T['B2'].astype(np.int64),T['m2'],T['sh2'])
        dif=np.abs(np.r_[f,h2,mqf]-row[1:44]); rel=dif/np.maximum(1,np.abs(row[1:44]))
        for j,v in enumerate(dif): worst[j]=max(worst.get(j,0),v)
        tdiff.append(int((dif[25:41]>0).sum()))
        nwin+=1
    pass
import collections
names=ml.FEATURE_NAMES+[f"trunk{i}" for i in range(16)]+["mq mean","mq slope"]
print("compared windows:",nwin)
for j,v in sorted(worst.items(),key=lambda t:-t[1])[:12]: print(f"{names[j]:30s} max abs diff {v:.2e}")
print("windows with any trunk output differing:",sum(1 for t in tdiff if t),"of",len(tdiff),collections.Counter(tdiff))
