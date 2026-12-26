# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Vector data graphics for the revised SoftwareX article.
"""
import math
import figures
from figures import Plot,NAVY,BLUE,GREY,PALE,ICE,RED,PAPER,W
MUTED='#7C93A6'
FAINT='#F6F8FB'
LIGHT='#E0ECF5'
AZURE='#4482AE'
def head(p,letter,title,t=14,x=1):
    p.label(x,t,letter,12.2,NAVY,True)
    p.label(x+20,t,title,11.6,NAVY,True)
def midpoint(p,x,y,s,size=9.5,color=GREY,b=False):p.label(x,y,s,size,color,b,'c')
def arrow(p,x,y,u,v,color=GREY,wide=1.15):
    p.line(x,y,u,v,color,wide)
    t=math.atan2(v-y,u-x)
    for a in (t-.5,t+.5):p.line(u,v,u-5*math.cos(a),v-5*math.sin(a),color,wide)
def signed(t,dig=0):
    return (f'{t:+.{dig}f}' if t else '0').replace('-','−')
def connect(p,pts,col,style='dot',w=1.5,r=3,dashes=None):
    for (x,y),(u,v) in zip(pts,pts[1:]):p.line(x,y,u,v,col,w,dashes)
    for x,y in pts:p.point(x,y,r,col,style)
def blend(t):
    t=max(0,min(1,t))
    lo=(241,246,250);hi=(26,75,115)
    return '#'+''.join(f'{round(a+(b-a)*t):02X}' for a,b in zip(lo,hi))
def flow():
    p=Plot('Figure_01',265,'From saved scores to a checked pair and an input replay')
    head(p,'A','Build one record for each run')
    p.line(2,24,472,24,PALE,1)
    for x,title,desc,second in [(4,'Register','Scores, unique IDs','and task description'),
           (172,'Apply','Freeze the cutoff.','Assign review weights.'),
           (335,'Evaluate','Join labels by ID.','Save rows and counts.')]:
        p.label(x,45,title,11.5,BLUE,True)
        p.label(x,63,desc,10,NAVY)
        p.label(x,77,second,10,NAVY)
    for a,b in [(130,161),(301,325)]:arrow(p,a,58,b,58)
    p.line(2,91,472,91,PALE)
    head(p,'B','Compare the two saved records',112)
    for x,name,col in [(5,'Check changes',NAVY),(172,'Trace errors',NAVY),(335,'Replay inputs',NAVY)]:
        p.label(x,137,name,11,col,True)
    for a,b in [(132,161),(301,325)]:arrow(p,a,133,b,133)
    for x,detail,detail2 in [(5,'Declared fields and','matched labels'),(172,'New, resolved and','common errors'),(335,'Original bytes and','recalculation')]:
        p.label(x,155,detail,10,GREY)
        p.label(x,169,detail2,10,GREY)
    p.block(2,183,470,31,ICE)
    p.label(10,203,'Mismatch',9.8,RED,True)
    p.label(78,203,'Stop',9.8,NAVY)
    p.label(172,203,'No input files',9.8,GREY,True)
    p.label(264,203,'Replay status remains unchecked',9.8,NAVY)
    p.label(3,237,'Four synthetic rows',10.6,NAVY,True)
    p.label(3,254,'First to second run',10,GREY)
    for i,row in enumerate(fig['demo']):
        x=169+i*81
        states=[('TP' if float(row[key])>=.5 else 'FN') if row['y'] else ('FP' if float(row[key])>=.5 else 'TN') for key in ('a','b')]
        midpoint(p,x,236,row['key'],10.2,NAVY,True)
        col=BLUE if states[0]=='FN' else RED if states[1]=='FN' else GREY
        midpoint(p,x-19,254,states[0],10,col,states[0]!=states[1])
        midpoint(p,x+19,254,states[1],10,col,states[0]!=states[1])
        arrow(p,x-8,250.5,x+8,250.5,col,1.0)
    p.end()
def transitions():
    p=Plot('Figure_02',315,'Observed errors after model replacement and expected errors after reassignment')
    head(p,'A','SVM to GNN at a common cutoff of 0.50')
    rates=fig['statistics']['rates']
    base=fig['pairs'];scale=1.00
    center=252
    p.label(3,38,'Error count',9.5,GREY,True)
    midpoint(p,183,38,'Resolved',10,BLUE,True)
    midpoint(p,317,38,'New',10,RED,True)
    p.label(469,38,'Net',10,NAVY,True,'r')
    p.line(center,46,center,109,GREY,1)
    for j,(label,row) in enumerate(zip(['FN','FP'],base)):
        y=61+33*j
        p.label(4,y+3,label,11,NAVY,True)
        p.label(34,y+3,row['svm']+' to '+row['gnn'],10,GREY)
        a=int(row['resolved']);b=int(row['introduced'])
        p.block(center-scale*a,y-7,scale*a,14,BLUE)
        p.block(center,y-7,scale*b,14,RED)
        p.label(center-scale*a-5,y+3,a,10.5,BLUE,True,'r')
        p.label(center+scale*b+5,y+3,b,10.5,RED,True)
        p.label(468,y+3,signed(b-a),11,NAVY,True,'r')
    for x,code,name,col in [(3,'fn_resolved','Prior misses resolved',BLUE),(243,'fn_new','Prior detections missed',RED)]:
        p.label(x,128,name,10.1,NAVY,True)
        p.label(x,146,f"{rates[code+'_num']} of {rates[code+'_den']}  ({float(rates[code+'_rate'])*100:.2f}%)",11,col,True)
    p.block(2,155,470,23,ICE)
    p.label(5,170,f"Changed  {rates['gross_num']}/{rates['gross_den']}  ({float(rates['gross_rate'])*100:.2f}%)",9.9,NAVY,True)
    p.label(242,170,f"Net  +{rates['net_num']}/{rates['net_den']}  (+{float(rates['net_rate'])*100:.2f} pp)",9.9,NAVY,True)
    head(p,'B','Fixed SVM scores, 1% review',202)
    p.label(3,221,'Change in expected residual FP count, Closest minus Random',10,GREY)
    r=fig['offsets']
    z=337
    p.line(z,231,z,308,GREY,.85)
    for i,(label,number,color) in enumerate([(r['decreased_rows']+' rows',-float(r['decrease']),BLUE),
        (r['increased_rows']+' rows',float(r['increase']),RED),('Net change',float(r['net_closest_minus_random']),NAVY)]):
        y=243+i*26
        p.label(4,y+3.4,label,10.4,NAVY,i==2)
        v=z+41*number
        p.block(min(v,z),y-6.5,abs(v-z),13,color)
        p.label(v+(6 if number>0 else -6),y+3.6,signed(number,3),10.2,color,True,'l' if number>0 else 'r')
    p.end()
def sitepairs():
    p=Plot('Figure_03',330,'Site-specific false negatives and turnover across score pairs')
    head(p,'A','Missed positives by site')
    head(p,'B','All 21 score pairs',14,251)
    p.line(235,1,235,322,PALE)
    p.label(3,37,'Site',9,GREY,True)
    p.label(55,37,'P',9,GREY,True,'r')
    midpoint(p,111,37,'Resolved',9.3,BLUE,True)
    midpoint(p,186,37,'New',9.3,RED,True)
    p.label(229,37,'Net',9,GREY,True,'r')
    p.line(159,45,159,306,GREY,.85)
    for j,q in enumerate(fig['sites']):
        y=53+j*15.1
        x=159
        a,b=int(q['fn_resolved']),int(q['fn_new'])
        p.label(3,y+3,q['group'],9.7,NAVY)
        p.label(55,y+3,q['p'],9.6,GREY,False,'r')
        if a:p.block(x-a*3.77,y-4,3.77*a,8,BLUE)
        if b:p.block(x,y-4,3.77*b,8,RED)
        p.label(229,y+3,signed(b-a),9.6,RED if b>a else NAVY,b>a,'r')
    for k in [-20,-10,0,5]:
        x=159+k*3.77
        p.line(x,306,x,310,GREY)
        midpoint(p,x,323,abs(k),9,GREY)
    p.label(252,37,'Changed decisions',10,GREY)
    xf=lambda x:286+173*(x+50)/100
    yf=lambda y:238-y*182/450
    p.block(xf(-8),56,xf(8)-xf(-8),182,ICE)
    for y in [0,100,200,300,400]:
        p.line(286,yf(y),459,yf(y),PALE,.8)
        p.label(279,yf(y)+3,y,9.5,GREY,False,'r')
    p.line(xf(0),55,xf(0),238,GREY,.75,[2,2])
    for x in (-50,-25,0,25,50):
        p.line(xf(x),238,xf(x),243,GREY)
        midpoint(p,xf(x),255,signed(x),9,GREY)
    midpoint(p,372,272,'Net error change',10,NAVY,True)
    for q in fig['model_pairs']:
        ix=int(q['net']);iy=int(q['gross'])
        x,y=xf(ix),yf(iy)
        marked=q['left']=='GNN' and q['right']=='RF'
        if marked:
            p.point(x,y,4.4,RED,'diamond')
            p.line(x+5,y+1,x+18,y+8,RED,.8)
            p.label(x+21,y+12,'GNN to RF',9.2,RED,True)
        elif q['kind']=='fusion':p.point(x,y,3.4,GREY,'ring')
        else:p.point(x,y,3.3,BLUE)
    for j,(label,c,kind) in enumerate([('Two components',BLUE,'dot'),('Includes a combined score',GREY,'ring')]):
        p.point(263,293+18*j,3,c,kind)
        p.label(275,296+18*j,label,9.6,NAVY)
    p.end()
def ordinal():
    p=Plot('Figure_04',279,'WFNS review budgets, expected differences and conditional equality')
    head(p,'A','Mean residual FP difference')
    p.label(4,34,'Highest minus Closest',10,GREY)
    head(p,'B','Equal FP counts (%)',14,253)
    for i,(name,color,kind) in enumerate([('Shared',BLUE,'dot'),('Independent',GREY,'ring')]):
        p.point(259+86*i,31,3.1,color,kind)
        p.label(267+86*i,34,name,9.3,GREY)
    for j in (0,1):
        x0=31+243*j
        x=lambda u:x0+183*(u-5)/45
        y=(lambda v:175-v*126/40) if j else (lambda v:175-(v+6)*126/9)
        p.block(x(25)-7,47,14,128,ICE)
        for t in ([0,10,20,30,40] if j else [-6,-4,-2,0,1,3]):
            p.line(x0-1,y(t),x0+185,y(t),GREY if not t else PALE,1 if not t else .7)
            p.label(x0-6,y(t)+3.4,str(t).replace('-','−'),9.4,GREY,False,'r')
        for rate in (5,15,25,35,45,50):
            p.line(x(rate),175,x(rate),180,GREY)
            midpoint(p,x(rate),192,rate,9.1,RED if rate==25 else GREY,rate==25)
        midpoint(p,x0+92,211,'Review budget (%)',10,NAVY,True)
        for rule in (['independent','shared_rank'] if j else ['shared_rank']):
            vals=[r for r in fig['ordinal'] if r['coupling']==rule]
            data=[(x(int(v['pct'])),y((100*float(v['eq'])) if j else float(v['mean']))) for v in vals]
            share=rule=='shared_rank'
            connect(p,data,BLUE if share else GREY,'dot' if share else 'ring',1.6 if share else 1.1,2.8 if share else 3.6,None if share else [3,2])
        if not j:p.point(x(25),y(0),4.3,RED,'diamond')
        else:
            for rec in [r for r in fig['ordinal'] if r['pct']=='25']:
                val=100*float(rec['eq'])
                p.label(x(25)+10,y(val)+3,f'{val:.2f}',9.5,BLUE if rec['coupling']=='shared_rank' else GREY,True)
    p.line(3,226,471,226,PALE,1)
    p.label(4,246,'At 25% review',10.2,RED,True)
    p.label(110,246,f"{val0['ZeroK']} of {val0['OrdinalN']} rows withheld",10,NAVY)
    p.label(4,266,'Both means',10.2,GREY,True)
    p.label(110,266,f"{val0['RemainSame']} FPs",10.3,NAVY,True)
    p.label(207,266,'Possible difference',10,GREY)
    p.label(329,266,signed(int(val0['MinSame']))+' to '+signed(int(val0['MaxSame'])),10.3,NAVY,True)
    p.end()
def detection():
    p=Plot('Figure_05',276,'Observed alerts and cost for the three specified comparison workflows')
    head(p,'A','Alerts on the same synthetic inputs')
    for x,title in [(288,'Inner join'),(365,'Checked'),(441,'Package')]:midpoint(p,x,39,title,9.8,GREY,True)
    for i,(label,group,events) in enumerate([('Key, label, policy or metadata','fault',False),('Changes after saving','fault',True),
                                         ('Valid comparisons','valid',None),('Same false unit on both sides','unobservable',None)]):
        y=58+i*23
        if i%2==0:p.block(2,y-12,470,20,FAINT)
        p.label(6,y+2,label,9.8,NAVY)
        for j,m in enumerate(['inner','checked','audit']):
            rows=[a for a in fig['detection'] if a['group']==group and a['method']==m and
                (events is None or (a['scenario'] in ['reordered_after','changed_bytes'])==events)]
            n=sum(int(q['n']) for q in rows);w=sum(int(q['alerts']) for q in rows)
            midpoint(p,[288,365,441][j],y+2,f'{w}/{n}',10.1,RED if (not w and i!=2) else BLUE if w else GREY,i!=2)
    p.line(2,144,472,144,PALE,1)
    head(p,'B','Median time per valid comparison (ms)',165)
    p.label(4,185,'All three sizes pooled, 144 comparisons per method',9.5,GREY)
    for i,(m,name,c) in enumerate([('inner','Inner join',MUTED),('checked','Checked pandas',BLUE),('audit','ScorePolicyAudit',NAVY)]):
        val=next(float(x['median_ms']) for x in fig['time_summary'] if x['n']=='all' and x['group']=='valid' and x['method']==m)
        y=206+i*26
        p.label(4,y+3,name,10,NAVY)
        p.block(130,y-6,1.54*val,12,c)
        p.label(137+1.54*val,y+3,f'{val:.2f}',10,NAVY,True)
    p.end()
def thresholds():
    p=Plot('Figure_S1',430,'Net change in errors over the common cutoff grid')
    p.label(3,14,'Net error change in each directed comparison',11.6,NAVY,True)
    p.label(4,35,'Each cell shows the sign of the change. Darker cells indicate larger magnitudes.',9.7,GREY)
    xs=[f'0.{i:02}' for i in range(10,91,5)]
    pairs=fig['model_pairs']
    lookup={(r['left'],r['right'],r['cutoff']):int(r['net']) for r in fig['threshold_grid']}
    center=122
    step=20.25
    absmax=max(map(abs,lookup.values()))
    p.label(4,57,'Left to right',9.5,GREY,True)
    for j,z in enumerate(xs):
        midpoint(p,center+j*step,57,z[1:],9.1,RED if z=='0.50' else GREY,z=='0.50')
    for i,row in enumerate(pairs):
        y=72+i*15.4
        p.label(4,y+3.2,row['left']+' to '+row['right'],9.4,NAVY)
        for j,z in enumerate(xs):
            x=center+j*step
            val=lookup[row['left'],row['right'],z]
            tone=(abs(val)/absmax)**.65
            p.block(x-9.75,y-7,19.5,14,blend(tone) if val else PAPER)
            midpoint(p,x,y+3.1,'+' if val>0 else '−' if val<0 else '0',9.6,PAPER if tone>.55 else NAVY,bool(val))
    p.line(3,396,471,396,PALE,.9)
    p.label(4,415,'Absolute change',9.4,GREY)
    for i,n in enumerate([0,10,25,50,absmax]):
        x=116+49*i
        p.block(x,406,14,11,blend((n/absmax)**.65))
        p.label(x+18,415,n,9.3,NAVY)
    p.label(467,415,'Red marks 0.50',9.3,RED,True,'r')
    p.end()
def granular():
    p=Plot('Figure_S2',369,'Storage precision, review budgets and rank dependence on ABIDE-I')
    for j,(title,key,note) in enumerate([('Split boundaries among ranked allocations','split','Seven score columns and three ranked rules at each budget'),
                ('Largest change in a sign probability','max_pp','Shared versus independent ordering, percentage points')]):
        base=13+j*173
        head(p,chr(65+j),title,base)
        p.label(3,base+19,note,9.8,GREY)
        p.label(3,base+40,'Places',9.7,GREY,True)
        for i,pct in enumerate(['1','5','10','15','20','25','30']):
            x=99+57*i
            midpoint(p,x,base+40,pct+'%',9.7,GREY,True)
            for k,d in enumerate(['raw','4','3','2','1']):
                r=next(a for a in fig['quota'] if a['group']=='OOF' and a['pct']==pct and a['digits']==d)
                y=base+55+21*k
                if not i:p.label(4,y+3.4,'Original' if d=='raw' else d,10,NAVY)
                t=float(r[key])/(float(r['eligible']) if not j else 10)
                label=(r['split']+'/'+r['eligible']) if j==0 else f"{float(r[key]):.2f}"
                p.block(x-28,y-9.5,55,19,blend(t))
                midpoint(p,x,y+3.5,label,10,PAPER if t>.54 else NAVY,t>.75)
                if j and pct=='25' and d=='1':p.line(x-27,y+9,x+26,y+9,RED,2)
    p.label(3,354,'Columns give the requested proportion of rows withheld for review.',9.8,GREY)
    p.end()
def performance():
    p=Plot('Figure_S3',412,'Observed median probability time and maximum process memory across synthetic inputs')
    head(p,'A','Time per call (seconds)')
    for j,(name,color,mark) in enumerate([('Exact',NAVY,'dot'),('Auto',BLUE,'square'),('Float64',GREY,'ring')]):
        x=264+j*70
        p.point(x,10,3.2,color,mark)
        p.label(x+8,14,name,9.3,color)
    head(p,'B','Peak working set (MiB)',223)
    for half in (0,1):
        for i,(grid,title) in enumerate([('0.1','Grid 0.1'),('0.01','Grid 0.01'),('continuous','Unique scores')]):
            x0=40+i*151.5
            xf=lambda n:x0+118*math.log(n/512)/math.log(1e6/512)
            top=48+half*205
            bottom=top+117
            mid=lambda v:(math.log10(v)+3)/6 if half==0 else v/400
            y=lambda v:bottom-mid(v)*117
            midpoint(p,x0+59,top-12,title,10.2,NAVY,True)
            for tick in ([.001,.01,.1,1,10,100,1000] if half==0 else [0,100,200,300,400]):
                p.line(x0-2,y(tick),x0+121,y(tick),PALE,.65)
                if i==0:p.label(x0-5,y(tick)+3,str(tick),9,GREY,False,'r')
            for n,tag in [(512,'512'),(10000,'10k'),(100000,'100k'),(1000000,'1M')]:
                x=xf(n)
                p.line(x,bottom,x,bottom+4,GREY)
                midpoint(p,x,bottom+16,tag,9.1,GREY)
            curves=[]
            for method,color,kind,r,dash in [('exact',NAVY,'dot',3.3,None),('float64',GREY,'ring',3.7,[2,2]),('auto',BLUE,'square',1.9,[4,2])]:
                data=[item for item in fig['memory' if half else 'times'] if item['grid']==grid and item['method']==method]
                points=sorted((xf(int(item['n'])),y(float(item['mib' if half else 'median']))) for item in data)
                if len(points)!=10:raise ValueError('performance series')
                for (x,a),(u,b) in zip(points,points[1:]):p.line(x,a,u,b,color,1.1,dash)
                curves.append((points,color,kind,r))
            for points,c,kind,r in curves:
                for x,v in points:p.point(x,v,r,c,kind)
    midpoint(p,242,406,'Number of rows (log scale)',10,NAVY,True)
    p.end()
def draw(dest,data,values):
    global fig,val0
    fig=data;val0=values
    figures.folder=dest
    dest.mkdir()
    for fn in [flow,transitions,sitepairs,ordinal,detection,thresholds,granular,performance]:fn()
