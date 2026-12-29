import {
  createHash,
  createHmac,
  timingSafeEqual
} from 'node:crypto';

const ORIGIN='https://fayez1000.github.io';
const REPO='fayez1000/abu-hisham-short-scanner';
const ROOT='https://api.github.com/repos/'+REPO+'/actions/';
const WORKFLOW='market-short-v36-4-unified-test.yml';

const BLOCKERS=[
  'market-short-current-v2210361.yml',
  'market-short-v36-2-absent-review.yml',
  'market-short-v36-3-dashboard-preview.yml',
  'market-short-current-v221036.yml',
  'market-short-final-operational-v221035.yml'
];

const VERSION='V36.5-CONTROL-1';
const TTL=4*60*60;
const COOLDOWN=5*60*1000;

function reply(status,data){
  return new Response(
    data===null?null:JSON.stringify(data),
    {
      status,
      headers:{
        'Content-Type':'application/json; charset=utf-8',
        'Cache-Control':'no-store',
        'Access-Control-Allow-Origin':ORIGIN,
        'Access-Control-Allow-Methods':'GET,POST,OPTIONS',
        'Access-Control-Allow-Headers':'Authorization,Content-Type',
        'Vary':'Origin'
      }
    }
  );
}

const digest=s=>createHash('sha256').update(s).digest();

const equal=(a,b)=>
  timingSafeEqual(digest(a),digest(b));

function validId(value){
  if(typeof value==='number' &&
     (!Number.isSafeInteger(value)||value<1))return false;
  return typeof value!=='object' &&
    /^[1-9][0-9]{0,19}$/.test(String(value??''));
}

function signature(secret,id,exp){
  return createHmac('sha256',secret)
    .update('abu-hisham-v365-status:'+id+':'+exp)
    .digest('hex');
}

function tracking(secret,runId){
  if(!validId(runId))throw Error('invalid ID');

  const id=String(runId);
  const exp=Math.floor(Date.now()/1000)+TTL;

  return {
    run_id:id,
    status_token:'v1.'+id+'.'+exp+'.'+signature(secret,id,exp),
    status_expires_utc:new Date(exp*1000).toISOString()
  };
}

function verifyTracking(secret,auth,id){
  if(!validId(id))return false;

  const match=/^Bearer v1\.([1-9][0-9]{0,19})\.([0-9]{10})\.([a-f0-9]{64})$/.exec(auth);

  if(!match || match[1]!==id)return false;

  const now=Math.floor(Date.now()/1000);
  const exp=Number(match[2]);

  if(exp<=now || exp>now+TTL)return false;

  return equal(
    match[3],
    signature(secret,id,exp)
  );
}

function sameRun(r,id){
  return String(r?.id)===String(id) &&
    r.head_branch==='main' &&
    r.head_repository?.full_name?.toLowerCase()===REPO &&
    r.event==='workflow_dispatch' &&
    String(r.path??'').split('@')[0]===('.github/workflows/'+WORKFLOW);
}

function ghHeaders(token){
  return {
    Authorization:'Bearer '+token,
    Accept:'application/vnd.github+json',
    'X-GitHub-Api-Version':'2026-03-10',
    'Content-Type':'application/json'
  };
}

async function listRuns(workflow,headers){

  const res=await fetch(
    ROOT+'workflows/'+workflow+'/runs?branch=main&per_page=30',
    {
      headers,
      cache:'no-store',
      signal:AbortSignal.timeout(9000)
    }
  );

  if(!res.ok)throw Error('list failed');

  const data=await res.json();

  if(!Array.isArray(data.workflow_runs) ||
     !data.workflow_runs.every(r=>
       validId(r.id) &&
       typeof r.status==='string'
     ))throw Error('invalid list');

  return data.workflow_runs;
}

async function status(request,url,secret,headers){

  const id=url.searchParams.get('run_id')||'';
  const supplied=request.headers.get('authorization')||'';

  if(supplied.length>1024 ||
     !verifyTracking(secret,supplied,id))
    return reply(401,{
      error:'STATUS_TOKEN_INVALID_OR_EXPIRED'
    });

  try{

    const res=await fetch(ROOT+'runs/'+id,{
      headers,
      cache:'no-store',
      signal:AbortSignal.timeout(10000)
    });

    if(res.status===404)
      return reply(404,{
        error:'RUN_NOT_VISIBLE_YET'
      });

    if(!res.ok)
      return reply(502,{
        error:'GITHUB_STATUS_ERROR'
      });

    const r=await res.json();

    if(!sameRun(r,id) ||
       typeof r.status!=='string')
      return reply(409,{
        error:'RUN_IDENTITY_MISMATCH'
      });

    return reply(200,{
      run_id:id,
      status:r.status,
      conclusion:r.conclusion??null,
      run_attempt:r.run_attempt??null,
      version:VERSION
    });

  }catch{

    return reply(502,{
      error:'GITHUB_STATUS_ERROR'
    });

  }
}

async function start(request,secret,headers){

  const supplied=request.headers.get('authorization')||'';

  if(supplied.length>1024 ||
     !equal(supplied,'Bearer '+secret))
    return reply(401,{
      error:'UNAUTHORIZED'
    });

  let results;

  try{

    results=await Promise.all(
      [WORKFLOW,...BLOCKERS].map(
        wf=>listRuns(wf,headers)
      )
    );

  }catch{

    return reply(502,{
      error:'GITHUB_STATUS_ERROR'
    });

  }

  const runs=results[0];

  const active=runs.find(
    r=>r.status!=='completed'
  );

  if(active){

    if(!sameRun(active,active.id))
      return reply(409,{
        error:'UNIFIED_RUN_IDENTITY_MISMATCH'
      });

    return reply(409,{
      status:'already_running',
      ...tracking(secret,active.id)
    });

  }

  const busy=results.slice(1).findIndex(
    rows=>rows.some(r=>r.status!=='completed')
  );

  if(busy!==-1){

    return reply(409,{
      status:'stage_busy',
      workflow:BLOCKERS[busy]
    });

  }

  const recent=runs.find(
    r=>Date.parse(r.created_at)>Date.now()-COOLDOWN
  );

  if(recent){

    if(!sameRun(recent,recent.id))
      return reply(409,{
        error:'UNIFIED_RUN_IDENTITY_MISMATCH'
      });

    return reply(429,{
      status:'cooldown',
      ...tracking(secret,recent.id)
    });

  }

  // Do not repeat a dispatch when the result is uncertain.

  try{

    const res=await fetch(
      ROOT+'workflows/'+WORKFLOW+'/dispatches',
      {
        method:'POST',
        headers,
        body:JSON.stringify({
          ref:'main'
        }),
        signal:AbortSignal.timeout(10000)
      }
    );

    if(res.status!==200)
      return reply(502,{
        error:'SCAN_REQUEST_UNCERTAIN'
      });

    const result=await res.json();

    if(!validId(result.workflow_run_id))
      return reply(502,{
        error:'SCAN_REQUEST_UNCERTAIN'
      });

    return reply(202,{
      status:'accepted',
      ...tracking(secret,result.workflow_run_id)
    });

  }catch{

    return reply(502,{
      error:'SCAN_REQUEST_UNCERTAIN'
    });

  }
}

export default {

  async fetch(request){

    const url=new URL(request.url);

    // Public health route: deployment version only.
    // Does not start workflows or expose configuration.

    if(request.method==='GET' &&
       url.searchParams.get('health')==='1'){

      return reply(200,{
        status:'online',
        version:VERSION
      });

    }

    if(request.headers.get('origin')!==ORIGIN)
      return reply(403,{
        error:'ORIGIN_NOT_ALLOWED'
      });

    if(request.method==='OPTIONS')
      return reply(204,null);

    if(!['GET','POST'].includes(request.method))
      return reply(405,{
        error:'METHOD_NOT_ALLOWED'
      });

    const secret=process.env.SCAN_CONTROL_PASSWORD;
    const token=process.env.SCANNER_GITHUB_TOKEN;

    if(!secret ||
       secret.length<24 ||
       secret.length>900 ||
       !token)
      return reply(503,{
        error:'NOT_CONFIGURED'
      });

    const headers=ghHeaders(token);

    if(request.method==='GET')
      return status(
        request,
        url,
        secret,
        headers
      );

    return start(
      request,
      secret,
      headers
    );

  }

};
