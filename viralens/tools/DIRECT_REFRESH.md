# Viralens free refresh — read straight from Instagram and YouTube Studio (no vidIQ, no credits)

All reading happens in the **built-in browser on Alok's PC** (signed in to Instagram as @the_kathalok and to YouTube Studio).
Read only: never click Boost, Edit, Delete, Reply, Follow or anything that changes the accounts.
Save each step's result as a JSON file under `/home/claude/raw/direct/` in the cloud shell (write the value the
javascript returned, exactly). Then run `direct_to_raw.py` and `build_data.py` (step 6). The data key comes from the
task's own instructions as the VANTAGE_KEY environment variable — never write it into any file.

Load the browser tools once with ToolSearch:
`select:mcp__remote-devices__Claude_Browser__navigate,mcp__remote-devices__Claude_Browser__javascript_tool,mcp__remote-devices__Claude_Browser__browser_batch`

## 1. Instagram grid → `ig_grid.json`
navigate `https://www.instagram.com/the_kathalok/` then javascript_tool:
```js
await new Promise(r=>setTimeout(r,3000));const seen=new Map();let stable=0;
for(let i=0;i<40&&stable<4;i++){const before=seen.size;document.querySelectorAll('main a[href*="/p/"],main a[href*="/reel/"]').forEach(a=>{const m=a.getAttribute('href').match(/\/(?:p|reel)\/([\w-]+)/);if(!m)return;const im=a.querySelector('img');if(!seen.has(m[1]))seen.set(m[1],{sc:m[1],reel:/\/reel\//.test(a.href),alt:im?(im.alt||'').slice(0,220):''});});
 window.scrollTo(0,document.documentElement.scrollHeight);await new Promise(r=>setTimeout(r,1300));stable=seen.size===before?stable+1:0;}
JSON.stringify([...seen.values()])
```
Also take the exact follower count on the same page:
```js
[...document.querySelectorAll('header [title]')].map(e=>e.getAttribute('title')).find(t=>/^[\d,]+$/.test(t||''))
```

## 2. Instagram per-post insights → `ig_insights.json`
For EVERY post in ig_grid.json, use browser_batch with about 12 posts per call. For each post (its shortcode `sc`)
add these three actions (the first one opens that post's insights page; replace SHORTCODE):
1. javascript_tool:
```js
const A='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';const sid=s=>{let n=0n;for(const c of s)n=n*64n+BigInt(A.indexOf(c));return n.toString();};setTimeout(()=>location.href='/insights/media/'+sid('SHORTCODE')+'/',50);'go'
```
2. computer `{"action":"wait","duration":2}`
3. javascript_tool:
```js
for(let n=0;n<20&&!/Follows/.test(document.body.innerText);n++)await new Promise(r=>setTimeout(r,500));const A='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';const toSc=id=>{let n=BigInt(id),s='';while(n>0n){s=A[Number(n%64n)]+s;n/=64n;}return s;};const t=document.body.innerText.split('\n').map(x=>x.trim());const num=v=>v==null?null:+(String(v).replace(/[^\d]/g,''))||0;const after=k=>{const i=t.indexOf(k);return i>=0?num(t[i+1]):null};const dbl=k=>{for(let i=0;i<t.length-2;i++)if(t[i]===k&&t[i+1]===k)return num(t[i+2]);return null};JSON.stringify({sc:toSc(location.pathname.split('/')[3]),views:dbl('Views')??after('Views'),viewers:after('Viewers')??after('Reach'),likes:after('Likes'),comments:after('Comments'),saves:after('Saves'),shares:after('Shares'),engaged:after('Accounts engaged'),follows:after('Follows')})
```
Collect every result into one JSON array (one object per post, keyed by `sc`). If a post returns views null, retry it once.
(Media ids are long numbers that get masked in tool output, so always work with shortcodes.)
To save time, read every post from the last 14 days each run, and all posts only in the 23:23 run — posts not read keep their last numbers.

## 3. Instagram account (last 30 days) → `ig_account.json`
navigate `https://www.instagram.com/accounts/insights/?timeframe=30` then:
```js
for(let n=0;n<20&&!/Total followers/.test(document.body.innerText);n++)await new Promise(r=>setTimeout(r,500));const t=document.querySelector('main').innerText.split('\n').map(x=>x.trim());const num=v=>+(String(v||'').replace(/[^\d]/g,''))||0;const after=k=>{const i=t.indexOf(k);return i>=0?num(t[i+1]):null};const tf=t.indexOf('Total followers');
JSON.stringify({views30:after('Views'),viewers30:after('Viewers'),interactions30:after('Interactions'),engaged30:after('Accounts engaged'),profileVisits30:after('Profile visits'),linkTaps30:after('External link taps'),followers:tf>0?num(t[tf-1]):null})
```
Then set `followers` to the exact count from step 1 (the header title), which is more precise.

## 4. YouTube Studio → `yt_studio.json`
navigate `https://studio.youtube.com/channel/UCBddLQKZRyENLTDNj4N6Taw/videos/short` then:
```js
const wait=ms=>new Promise(r=>setTimeout(r,ms));for(let n=0;n<20&&!document.querySelector('ytcp-video-row');n++)await wait(500);
const out=new Map();for(let page=0;page<10;page++){await wait(1200);
 document.querySelectorAll('ytcp-video-row').forEach(r=>{const a=r.querySelector('a[href*="/video/"]');if(!a)return;const id=a.getAttribute('href').split('/')[2];const c=[...r.querySelectorAll('.cell-body')].map(x=>x.innerText.replace(/\s+/g,' ').trim());const t=r.querySelector('#video-title');
  out.set(id,{id,title:t?t.innerText.trim():'',vis:c[3]||'',date:(c[4]||'').replace(/\s*(Published|Scheduled|Uploaded|Premiered).*$/,''),views:(c[5]||'0').replace(/[^\d]/g,''),comments:(c[6]||'0').replace(/[^\d]/g,''),type:location.pathname.endsWith('/short')?'short':'long'});});
 const nx=document.querySelector('#navigate-after');if(!nx||nx.hasAttribute('disabled')||nx.getAttribute('aria-disabled')==='true')break;nx.click();}
JSON.stringify([...out.values()])
```
Repeat on `https://studio.youtube.com/channel/UCBddLQKZRyENLTDNj4N6Taw/videos/upload` (long videos) with the same code and
merge both arrays into yt_studio.json.

## 5. YouTube subscribers → `yt_channel.json`
navigate `https://www.youtube.com/channel/UCBddLQKZRyENLTDNj4N6Taw` then:
```js
await new Promise(r=>setTimeout(r,4000)); const s=JSON.stringify(window.ytInitialData||{}); (s.match(/"content":"([^"]*subscriber[^"]*)"/i)||[null,''])[1]
```
Write `{"subscribers": <the number>}` (only if exact — no K/M; otherwise use the latest number in viralens/hourly.json).

## 6. Build (VANTAGE_KEY set from the task's instructions)
```
cd /home/claude/site/viralens/tools
python3 direct_to_raw.py /home/claude/raw/direct /home/claude/raw /home/claude/site/viralens
cp earnings.json /home/claude/raw/earnings.json
python3 build_data.py /home/claude/raw /home/claude/site/viralens
```
build_data must print pieces>0 and followers>0.
