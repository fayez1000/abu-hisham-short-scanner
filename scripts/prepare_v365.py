"""Prepare a validated V36.5 page from the V36.4 unified artifact."""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

VERSION = "V36.5-DASHBOARD-1"

EXCHANGES = {
    "NASDAQ",
    "NYSE",
    "NYSE AMERICAN"
}

TABS = {
    "matches", "absent_low", "absent_all",
    "verified", "unresolved", "watch",
    "zero", "market", "ledger", "unknown",
    "events"
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def timestamp(s):
    t = datetime.fromisoformat(
        s.replace("Z", "+00:00")
    )
    require(
        t.tzinfo is not None,
        "Missing timezone"
    )
    return t


def replace_once(text, old, new):
    require(
        text.count(old) == 1,
        "Template changed: " + old[:60]
    )
    return text.replace(old, new, 1)


def safe_json(data):
    return json.dumps(
        data,
        ensure_ascii=False,
        allow_nan=False
    ).replace("<", "\\u003c")


STYLE = """
#v365-form{
  display:flex;
  gap:8px;
  flex-wrap:wrap
}

#v365-form input{
  flex:1;
  min-width:135px;
  font-size:16px
}

#v365-start{
  width:auto;
  background:#47d4a2;
  color:#08251e;
  font-weight:800
}

#v365-refresh{
  width:auto;
  margin-top:8px
}

#v365-status{
  color:#f2d17b;
  overflow-wrap:anywhere
}

#v365-status[data-kind="ok"]{
  color:#47d4a2
}

#v365-status[data-kind="error"]{
  color:#ff9b9b
}

/* V36.5 native RTL sticky table */

#port{
  direction:rtl;
  width:100%;
  max-width:100%;
  min-width:0;
  position:relative;
  overflow:auto;
  overscroll-behavior:none;
  overflow-anchor:none;
  isolation:isolate;
  --w:100px
}

#port table{
  direction:rtl;
  table-layout:fixed;
  border-collapse:separate;
  border-spacing:0;
  margin:0;
  width:calc(var(--w)*4 + 1450px);
  min-width:0
}

#port thead{
  position:static
}

/* Freeze all column headings vertically */

#port thead th{
  position:sticky;
  top:0;
  z-index:3;
  background:#203149
}

/* Freeze the symbol column horizontally */

#port tbody td:first-child:not([colspan]){
  position:sticky;
  right:0;
  z-index:2;
  background:#152237;
  box-shadow:-1px 0 #30435d
}

/* Freeze the upper-right corner */

#port thead th:first-child{
  right:0;
  z-index:4;
  box-shadow:-1px 0 #30435d
}

#port tbody td[colspan]{
  position:static;
  box-shadow:none
}

#port th:nth-child(-n+4),
#port td:nth-child(-n+4){
  white-space:nowrap
}

@media(max-width:350px){

  #port th:nth-child(-n+4),
  #port td:nth-child(-n+4){
    font-size:11px
  }

}
"""


LAYOUT = r"""
(()=>{

  const port=document.getElementById('port');

  const fit=()=>{

    const w=Math.max(
      1,
      Math.min(
        112,
        Math.floor(port.clientWidth/4)
      )
    );

    if(
      port.style.getPropertyValue('--w')
      !==w+'px'
    ){

      port.style.setProperty(
        '--w',
        w+'px'
      );

      port.scrollLeft=0;

    }

  };

  fit();

  if(typeof ResizeObserver==='function'){

    new ResizeObserver(fit).observe(port);

  }else{

    window.addEventListener('resize',fit);

  }

})();
"""


PANEL = """
<p>
<a href="../v36/">فتح V36 السابق</a>
</p>

<section class="panel">

<h2>إجراء فحص جديد · V36.5</h2>

<form id="v365-form">

<input
  id="v365-password"
  type="password"
  required
  minlength="24"
  maxlength="900"
  autocomplete="off"
  spellcheck="false"
  aria-label="كلمة مرور الفحص"
  placeholder="كلمة مرور الفحص">

<button
  id="v365-start"
  type="submit"
  disabled>
  فحص جديد · SCAN NOW
</button>

</form>

<p
  id="v365-status"
  role="status"
  aria-live="polite">
  جاري تهيئة التحكم…
</p>

<button
  id="v365-refresh"
  type="button">
  تحديث التقرير
</button>

<p id="v365-time" class="muted"></p>

<p class="muted">
يُعرض التقرير السابق حتى يكتمل الفحص الموحد
وينشر تقريره. لا تُحفظ كلمة مرور الفحص.
</p>

<p>
<a href="https://github.com/fayez1000/abu-hisham-short-scanner/actions/workflows/market-short-v36-4-unified-test.yml">
متابعة التشغيل في GitHub
</a>
</p>

</section>
"""


CONTROL = r"""
(()=>{

 const $=id=>document.getElementById(id);

 const API=
 'https://abu-hisham-short-control.vercel.app/api/scan-v365';

 const PATH=
 '/abu-hisham-short-scanner/v365/';

 const KEY='abu-hisham-v365-tracking';

 const MAX=180*60000;

 const meta=JSON.parse(
   $('v365-meta').textContent
 );

 const live=
   location.origin==='https://fayez1000.github.io'
   &&
   [PATH,PATH+'index.html'].includes(
     location.pathname
   );

 const validId=x=>
   /^[1-9][0-9]{0,19}$/.test(
     String(x??'')
   );

 const wait=ms=>
   new Promise(r=>setTimeout(r,ms));

 const status=(msg,kind='')=>{

   $('v365-status').textContent=msg;

   $('v365-status').dataset.kind=kind;

 };

 const lock=on=>{

   $('v365-start').disabled=on||!live;

   $('v365-password').disabled=on||!live;

 };

 const save=t=>{

   try{

     sessionStorage.setItem(
       KEY,
       JSON.stringify(t)
     );

   }catch{}

 };

 const clear=()=>{

   try{

     sessionStorage.removeItem(KEY);

   }catch{}

 };

 const freshUrl=()=>
   new URL(
     PATH+'?t='+Date.now(),
     location.origin
   );

 let navigating=false;

 const reload=()=>{

   navigating=true;

   location.replace(freshUrl().href);

 };

 $('v365-time').textContent=

   'اكتمال التقرير الموحد: '+

   new Date(meta.completed_utc).toLocaleString(
     'ar-SA',
     {
       timeZone:'Asia/Riyadh',
       calendar:'gregory'
     }
   )+

   ' (السعودية) | Run: '+meta.unified_run;


 async function latest(){

   try{

     const r=await fetch(

       freshUrl(),

       {
         cache:'no-store',
         signal:AbortSignal.timeout(20000)
       }

     );

     if(!r.ok)return null;

     const doc=new DOMParser().parseFromString(

       await r.text(),

       'text/html'

     );

     const m=JSON.parse(
       doc.getElementById('v365-meta').textContent
     );

     return (

       m.version==='V36.5-DASHBOARD-1'

       && validId(m.unified_run)

       && Number.isFinite(
         Date.parse(m.completed_utc)
       )

     )?m:null;

   }catch{

     return null;

   }

 }


 let monitoring=false;


 async function monitor(t){

   if(monitoring)return;

   monitoring=true;

   lock(true);

   save(t);

   try{

     while(Date.now()<t.at+MAX){

       if(

         validId(t.id)

         && String(meta.unified_run)===String(t.id)

       ){

         status(
           'اكتمل الفحص الموحد ونُشر تقرير التشغيل المطلوب.',
           'ok'
         );

         return;

       }

       const m=await latest();

       if(

         m

         && validId(t.id)

         && String(m.unified_run)===String(t.id)

       ){

         reload();

         return;

       }


       if(!validId(t.id)){

         status(
           'لم نتأكد من رقم التشغيل. لا تعِد الطلب؛ تحقق من GitHub.',
           'error'
         );

         if(

           m

           && m.unified_run!==t.baseline

           && Date.parse(m.completed_utc)>=t.at

         ){

           status(
             'ظهر تقرير أحدث دون إثبات ارتباطه بطلبك. حدّث الصفحة وراجع GitHub.'
           );

           return;

         }

       }else{

         try{

           const r=await fetch(

             API+'?run_id='+encodeURIComponent(t.id),

             {
               headers:{
                 Authorization:'Bearer '+t.token
               },

               cache:'no-store',

               signal:AbortSignal.timeout(20000)
             }

           );

           const v=await r.json();

           if(

             r.ok

             && String(v.run_id)===String(t.id)

           ){

             if(v.status==='completed'){

               if(v.conclusion!=='success'){

                 status(

                   'انتهى الفحص دون نجاح: '+

                   String(v.conclusion)+

                   ' · التقرير السابق محفوظ.',

                   'error'

                 );

                 return;

               }

               status(
                 'نجحت مراحل الفحص. بانتظار نشر التقرير المطلوب…'
               );

             }else{

               status(

                 v.status==='in_progress'

                 ?'الفحص الموحد قيد التنفيذ…'

                 :'طلب الفحص في انتظار التنفيذ…'

               );

             }

           }else{

             status(
               'تعذر قراءة حالة التشغيل؛ نتابع نشر التقرير.'
             );

           }

         }catch{

           status(
             'الاتصال مؤقتاً غير متاح؛ نتابع نشر التقرير.'
           );

         }

       }

       await wait(30000);

     }

     status(

       'انتهت مدة المتابعة دون تأكيد النشر. تحقق من GitHub قبل إعادة الطلب.',

       'error'

     );

   }finally{

     monitoring=false;

     if(!navigating){

       clear();

       lock(false);

     }

   }

 }


 $('v365-refresh').onclick=()=>{

   if(live)reload();

 };


 $('v365-form').onsubmit=async e=>{

   e.preventDefault();

   if(!live||$('v365-start').disabled)return;

   let password=$('v365-password').value;

   $('v365-password').value='';

   lock(true);

   const t={

     id:null,

     token:null,

     baseline:String(meta.unified_run),

     at:Date.now()

   };

   save(t);

   status('جاري إرسال طلب الفحص الموحد…');

   try{

     const r=await fetch(

       API,

       {
         method:'POST',

         headers:{
           Authorization:'Bearer '+password
         },

         cache:'no-store',

         signal:AbortSignal.timeout(40000)
       }

     );

     password='';

     const v=await r.json();

     if(

       r.status===202

       ||

       (
         r.status===409
         && v.status==='already_running'
       )

       ||

       (
         r.status===429
         && v.status==='cooldown'
       )

     ){

       if(

         validId(v.run_id)

         && typeof v.status_token==='string'

       ){

         t.id=String(v.run_id);

         t.token=v.status_token;

       }

       status('نتابع التشغيل المطلوب…');

       await monitor(t);

     }else if(r.status===401){

       status(
         'كلمة مرور الفحص غير صحيحة.',
         'error'
       );

     }else if(

       r.status===409

       && v.status==='stage_busy'

     ){

       status(
         'توجد مرحلة أخرى قيد التنفيذ. انتظر اكتمالها.',
         'error'
       );

     }else if(r.status===503){

       status(
         'خدمة التحكم غير مهيأة. راجع Vercel.',
         'error'
       );

     }else if(v.error==='SCAN_REQUEST_UNCERTAIN'){

       await monitor(t);

     }else{

       status(

         'تعذر بدء الفحص. رمز الخطأ: '+r.status,

         'error'

       );

     }

   }catch{

     await monitor(t);

   }finally{

     password='';

     if(!navigating){

       clear();

       lock(false);

     }

   }

 };


 lock(false);


 if(!live){

   status(
     'معاينة محلية: الفحص غير متاح قبل نشر V36.5.'
   );

   $('v365-refresh').disabled=true;

   return;

 }


 status('جاهز لطلب فحص موحد جديد.');


 try{

   const t=JSON.parse(

     sessionStorage.getItem(KEY)||'null'

   );

   if(

     t

     && Number.isFinite(t.at)

     && t.at<=Date.now()

     && Date.now()<t.at+MAX

     && (

       t.id==null

       ||

       (

         validId(t.id)

         && typeof t.token==='string'

       )

     )

   ){

     monitor(t);

   }else{

     clear();

   }

 }catch{

   clear();

 }

})();
"""


def build(source, destination, run_id):

    s = json.loads(
        (source / "summary.json").read_text(
            encoding="utf-8"
        )
    )

    html = (source / "index.html").read_text(
        encoding="utf-8"
    )

    require(
        s["version"] == "V36.4-UNIFIED-TEST-1",
        "Unexpected version"
    )

    require(
        s["published"] is False,
        "Unexpected source publication flag"
    )

    require(
        str(s["unified_run"]) == str(run_id),
        "Wrong unified run"
    )

    for k in (
        "unified_run",
        "base_run",
        "review_run",
        "preview_run"
    ):

        require(
            re.fullmatch(
                r"[1-9][0-9]*",
                str(s[k])
            ),
            "Invalid run: " + k
        )

    matches = re.findall(
        r'<script type="application/json" id="data">([\s\S]*?)</script>',
        html
    )

    require(
        len(matches) == 1,
        "Missing or duplicate report data"
    )

    p = json.loads(matches[0])

    t = p["tabs"]

    require(
        set(t) == TABS,
        "Wrong tabs"
    )

    require(
        {
            k: len(v)
            for k, v in t.items()
        } == s["counts"],
        "Wrong counts"
    )

    require(
        all(
            type(r) is list and len(r) == 15
            for rows in t.values()
            for r in rows
        ),
        "Wrong row schema"
    )

    for k in ("base_run", "review_run"):

        require(
            str(p[k]) == str(s[k]),
            "Stage mismatch: " + k
        )

    require(
        p["snapshot"] == s["ibkr_snapshot"],
        "Snapshot mismatch"
    )

    require(
        timestamp(p["base"])
        <= timestamp(p["review"])
        <= timestamp(s["completed_utc"]),
        "Bad report order"
    )

    require(
        all(
            r[1] is None and r[2] is None
            for r in
            t["absent_all"] + t["absent_low"]
        ),
        "Invented short or CTB"
    )

    require(
        all(

            type(r[1]) is int

            and 0 <= r[1] <= 10000

            and type(r[4]) in (int, float)

            and 0 < r[4] < 5000000

            and r[8] in EXCHANGES

            for r in t["matches"]

        ),
        "Invalid candidate"
    )

    meta = {

        "version": VERSION,

        "unified_run": str(run_id),

        "completed_utc": s["completed_utc"]

    }

    html = replace_once(

        html,

        "<title>Abu Hisham V36.3 Preview</title>",

        "<title>Abu Hisham V36.5</title>"

    )

    html = replace_once(

        html,

        "ABU HISHAM · V36.3",

        "ABU HISHAM · V36.5"

    )

    html = replace_once(

        html,

        "معاينة مستقلة — لا تشغّل فحصاً جديداً.",

        "تقرير الفحص الموحد — ليس لحظياً."

    )

    html = replace_once(

        html,

        "</style>",

        STYLE + "\n</style>"

    )

    # Correct the legacy horizontal scroll reset.
    # Native RTL starts at scrollLeft=0.

    resets = re.findall(

        r"\$\('port'\)\.scrollLeft\s*=\s*\$\('port'\)\.scrollWidth\s*-\s*\$\('port'\)\.clientWidth\s*;",

        html

    )

    require(

        len(resets) == 1,

        "Unexpected table scroll reset"

    )

    html = replace_once(

        html,

        resets[0],

        "$('port').scrollLeft=0;"

    )

    html = replace_once(

        html,

        "</h1>",

        "</h1>\n" + PANEL

    )

    old = re.findall(

        r'<section class="panel">\s*<h2>الفحص اليدوي للاختبار</h2>[\s\S]*?</section>',

        html

    )

    require(

        len(old) == 1,

        "Old manual section not found"

    )

    html = replace_once(

        html,

        old[0],

        ""

    )

    html = replace_once(

        html,

        "</body>",

        '<script type="application/json" id="v365-meta">'

        + safe_json(meta)

        + '</script>\n'

        + '<script>'

        + LAYOUT

        + '</script>\n'

        + '<script>'

        + CONTROL

        + '</script>\n</body>'

    )

    destination.mkdir(
        parents=True,
        exist_ok=True
    )

    (destination / "index.html").write_text(

        html,

        encoding="utf-8"

    )

    print(

        "V36.5 validated, run:",

        run_id,

        "counts:",

        s["counts"]

    )


if __name__ == "__main__":

    require(

        len(sys.argv) == 4,

        "Usage: prepare_v365.py SOURCE DESTINATION RUN_ID"

    )

    build(

        Path(sys.argv[1]),

        Path(sys.argv[2]),

        sys.argv[3]

    )
