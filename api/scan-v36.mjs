import {createHash,timingSafeEqual} from 'node:crypto';

const ORIGIN='https://fayez1000.github.io';

const API='https://api.github.com/repos/fayez1000/abu-hisham-short-scanner/actions/workflows/market-short-current-v221036.yml';

const hash=s=>createHash('sha256').update(s).digest();

function reply(status,data){

  return new Response(
    data===null?null:JSON.stringify(data),
    {
      status,
      headers:{
        'Content-Type':'application/json',
        'Cache-Control':'no-store',
        'Access-Control-Allow-Origin':ORIGIN,
        'Access-Control-Allow-Methods':'POST,OPTIONS',
        'Access-Control-Allow-Headers':'Authorization,Content-Type',
        'Vary':'Origin'
      }
    }
  );

}

export default {

  async fetch(request){

    if(request.headers.get('origin')!==ORIGIN)
      return reply(403,{
        error:'ORIGIN_NOT_ALLOWED'
      });

    if(request.method==='OPTIONS')
      return reply(204,null);

    if(request.method!=='POST')
      return reply(405,{
        error:'METHOD_NOT_ALLOWED'
      });

    const secret=process.env.SCAN_CONTROL_PASSWORD;
    const token=process.env.SCANNER_GITHUB_TOKEN;

    if(!secret||secret.length<24||!token)
      return reply(503,{
        error:'NOT_CONFIGURED'
      });

    const supplied=
      request.headers.get('authorization')||'';

    if(
      supplied.length>1024||
      !timingSafeEqual(
        hash(supplied),
        hash('Bearer '+secret)
      )
    )
      return reply(401,{
        error:'UNAUTHORIZED'
      });

    const headers={
      Authorization:'Bearer '+token,
      Accept:'application/vnd.github+json',
      'X-GitHub-Api-Version':'2026-03-10',
      'Content-Type':'application/json'
    };

    try{

      const list=await fetch(
        API+'/runs?branch=main&per_page=20',
        {
          headers,
          signal:AbortSignal.timeout(12000)
        }
      );

      if(!list.ok)
        return reply(502,{
          error:'GITHUB_STATUS_ERROR'
        });

      const {workflow_runs:runs}=await list.json();

      if(!Array.isArray(runs))
        return reply(502,{
          error:'INVALID_RUN_LIST'
        });

      const active=runs.find(
        r=>r.status!=='completed'
      );

      if(active)
        return reply(409,{
          status:'already_running',
          run_id:active.id
        });

      const recent=runs.find(
        r=>Date.parse(r.created_at)>
          Date.now()-300000
      );

      if(recent)
        return reply(429,{
          status:'cooldown',
          run_id:recent.id
        });

      const dispatched=await fetch(
        API+'/dispatches',
        {
          method:'POST',
          headers,
          body:JSON.stringify({
            ref:'main'
          }),
          signal:AbortSignal.timeout(12000)
        }
      );

      if(!dispatched.ok)
        return reply(502,{
          error:'GITHUB_DISPATCH_ERROR'
        });

      if(dispatched.status===200){

        const result=await dispatched
          .json()
          .catch(()=>null);

        const id=result?.workflow_run_id;

        return reply(202,{
          status:'accepted',
          run_id:/^\d+$/.test(String(id??''))
            ?String(id)
            :null
        });

      }

      return reply(202,{
        status:'accepted',
        run_id:null
      });

    }catch{

      return reply(502,{
        error:'SCAN_REQUEST_UNCERTAIN'
      });

    }

  }

};
