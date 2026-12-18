// Browser-only replay adapter; never sends or accepts real credentials or uploads.
import fixture from './public-demo-fixture.json';

type Role='analyst'|'reviewer';
type Case=Omit<typeof fixture.snapshots[keyof typeof fixture.snapshots]['cases'][number],'status'|'revision'|'assignee'> & {
  status:string; revision:number; assignee:string|null;
};
type Event={id:string;timestamp:string;actor:string;action:string;target:string;details:Record<string,unknown>};
const clone=<T,>(v:T):T=>structuredClone(v);
const state=clone(fixture);
const snapshots=state.snapshots as Record<string,{run:any;summary:any;cases:Case[]}>;
const audit:Event[]=state.periods.map(period=>({
  id:'snapshot-'+period,timestamp:snapshots[period].run.created_at,actor:'Python fixture',
  action:'reconciliation.completed',target:snapshots[period].run.id,
  details:{period,exceptions:snapshots[period].summary.exception_count}
})).reverse();
let role:Role='analyst';
const email=()=>role+'@demo.invalid';
const user=()=>({name:role==='analyst'?'Alex Morgan':'Sam Rivera',email:email(),role,tenant:'browser-demo'});
export function selectRole(value:Role){role=value;return user()}
export function getCsv(period:string){
  const cols=['id','client','project','activity_id','kind','expected_cents','billed_cents','delta_cents','risk_score','status'] as const;
  const csv=(v:unknown)=>'"'+String(v??'').replaceAll('"','""')+'"';
  return cols.join(',')+'\n'+getSnapshot(period).cases.map(c=>cols.map(k=>csv(c[k])).join(',')).join('\n')+'\n';
}
function getSnapshot(period:string){const s=snapshots[period];if(!s)throw Error('Choose an available synthetic period');return s}
function getCase(id:string){
  const c=Object.values(snapshots).flatMap(s=>s.cases).find(c=>c.id===id);
  if(!c)throw Error('Case not found');return c;
}
function addEvent(action:string,target:string,details:Record<string,unknown>){
  audit.unshift({id:crypto.randomUUID(),timestamp:new Date().toISOString(),actor:email(),action,target,details});
}
function dashboard(period:string){
  const s=getSnapshot(period);const counts:Record<string,number>={};
  s.cases.forEach(c=>counts[c.status]=(counts[c.status]||0)+1);
  const sum=(statuses:string[])=>s.cases.filter(c=>statuses.includes(c.status)&&['unbilled_work','underbilling'].includes(c.kind))
    .reduce((n,c)=>n+Math.max(0,c.delta_cents||0),0);
  return {period,run:s.run,summary:s.summary,status_counts:counts,confirmed_cents:sum(['confirmed','resolved']),resolved_cents:sum(['resolved']),
    history:state.periods.map(p=>({period:p,...snapshots[p].summary})),cases:s.cases,demo_mode:true};
}
export async function demoApi<T>(path:string, options:RequestInit={}):Promise<T>{
  const url=new URL(path,'https://demo.invalid'), p=url.pathname;
  const method=(options.method||'GET').toUpperCase();
  const body=typeof options.body==='string'?JSON.parse(options.body):{};
  let data:unknown;
  if(method==='GET'){
    if(p==='/periods')data=state.periods;
    else if(p==='/me')data=user();
    else if(p==='/dashboard')data=dashboard(url.searchParams.get('period')||'2026-11');
    else if(p==='/model')data=state.model;
    else if(p==='/audit')data=audit;
    else if(p.startsWith('/data/')){
      const key=p.slice(6) as keyof typeof state.datasets;
      if(!Object.hasOwn(state.datasets,key))throw Error('Unknown dataset');
      data=state.datasets[key];
    }else if(p.startsWith('/cases/')){
      const c=getCase(p.slice(7));
      data={...c,trail:audit.filter(e=>e.target===c.id).reverse()};
    }else throw Error('Unavailable in the browser demonstration');
  }else if(method==='POST'&&p==='/reconcile'){
    if(role!=='analyst')throw Error('Select the analyst role to replay reconciliation');
    const s=getSnapshot(body.period);
    addEvent('snapshot.replayed',s.run.id,{period:body.period,exceptions:s.summary.exception_count});
    data={...s.run,summary:s.summary,reused:true};
  }else if(method==='POST'&&p.endsWith('/investigate')){
    const id=p.split('/')[2];getCase(id);
    data=state.investigations[id as keyof typeof state.investigations];
  }else if(method==='POST'&&p.endsWith('/transition')){
    const c=getCase(p.split('/')[2]);
    const allowed:Record<string,string[]>={open:['in_review'],in_review:['confirmed','dismissed'],confirmed:['resolved'],dismissed:[],resolved:[]};
    if(c.revision!==body.revision||!allowed[c.status]?.includes(body.status))throw Error('Invalid or stale transition');
    const comment=String(body.comment||'').trim();
    if(comment.length<3||comment.length>1500)throw Error('Use a 3–1500 character synthetic review note');
    if(body.status==='in_review'){
      if(role!=='analyst')throw Error('An analyst must start review');
      c.assignee=email();
    }else if(role!=='reviewer'||c.assignee===email())throw Error('Select the independent reviewer role');
    if(body.status==='resolved'&&!String(body.resolution_reference||'').trim())throw Error('Enter a synthetic resolution reference');
    const previous=c.status;c.status=body.status;c.revision++;
    addEvent('case.'+c.status,c.id,{from:previous,to:c.status,comment,resolution_reference:body.resolution_reference||null});
    data=c;
  }else throw Error('Unavailable in the browser demonstration');
  return clone(data) as T;
}
