"""Lossless shared row metadata for the local offline R11 artifact."""
def natives(data):
    s=data.get('tonedContractBenchmark',{}).get('schemes',{})
    return [n for n in [s.get('snowJiandao'),*s.get('research',{}).values()] if n]

def restore(data):
    pool=data.get('tonedFilterRowPool')
    if not pool:return data
    if pool['version']!=1:raise ValueError('unknown filter pool')
    for n in natives(data):
        packed=n.get('filterRowsPacked')
        if not packed:continue
        if 'filterRows' in n:raise ValueError('invalid filter encoding')
        ver=packed.get('version')
        if ver==1:
            n['filterRows']=[[pool['rows'][i][0],pool['rows'][i][1],main,terminal,pool['rows'][i][2],pool['rows'][i][3]] for i,main,terminal in packed['rows']]
        elif ver==2:
            codes=packed.get('codes')
            if not isinstance(codes,str):raise ValueError('invalid filter encoding')
            lines=codes.split('\n') if codes else []
            if packed.get('sequential'):
                idxs=range(len(lines))
            else:
                raw_idx=packed.get('indices')
                if not isinstance(raw_idx,str):raise ValueError('invalid filter reference')
                idxs=[int(x,36) for x in raw_idx.split(',')] if raw_idx else []
                if len(idxs)!=len(lines):raise ValueError('invalid filter reference')
            out=[]
            for idx,line in zip(idxs,lines):
                if idx<0 or idx>=len(pool['rows']):raise ValueError('invalid filter reference')
                if '\t' in line:
                    main,terminal=line.split('\t',1)
                elif ' ' in line:
                    main,suffix=line.split(' ',1);terminal=main+suffix
                else:
                    main=terminal=line
                text,reading,weight,kind=pool['rows'][idx]
                out.append([text,reading,main,terminal,weight,kind])
            n['filterRows']=out
        else:
            raise ValueError('invalid filter encoding')
        del n['filterRowsPacked']
    del data['tonedFilterRowPool']
    return data

def compact(data):
    restore(data)
    pool=[];indices={};count=0
    for n in natives(data):
        if 'filterRows' not in n:continue
        rows=n.pop('filterRows');packed=[]
        for text,reading,main,terminal,weight,kind in rows:
            descriptor=(text,reading,weight,kind)
            index=indices.get(descriptor)
            if index is None:index=len(pool);indices[descriptor]=index;pool.append(list(descriptor))
            packed.append([index,main,terminal]);count+=1
        n['filterRowsPacked']={'version':1,'rows':packed}
    data['tonedFilterRowPool']={'version':1,'rows':pool}
    return dict(rows=count,sharedDescriptors=len(pool))
