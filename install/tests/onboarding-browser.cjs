const {chromium}=require('playwright');
const {spawn}=require('child_process');const fs=require('fs');const path=require('path');
(async()=>{
 fs.mkdirSync('.preview',{recursive:true});
 const dir=fs.mkdtempSync('/tmp/galaxy-capture-');
 const server=spawn('python3',['install/onboarding/server.py','--page','views/galaxy/site/welcome.html','--ready',dir+'/ready','--answers',dir+'/answers','--idle-timeout','60']);
 let browser;
 try{
  for(let i=0;i<100&&!fs.existsSync(dir+'/ready');i++)await new Promise(r=>setTimeout(r,50));
  browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
  const page=await browser.newPage({viewport:{width:1280,height:960},reducedMotion:'reduce'});const errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(JSON.parse(fs.readFileSync(dir+'/ready')).url);await page.waitForTimeout(200);
  for(let step=0;step<15;step++){
   if(step===8){await page.locator('#daemon_name').fill('Nova');}
   if(step===9){await page.locator('input[value=later]').check();}
   if(step===10){await page.locator('input[value=yes]').check();}
   if(step===11){await page.locator('input[value=remarkable]').check();}
   if(step===12){await page.locator('input[value=yes]').check();}
   if(step===13){await page.locator('#first_priority').fill('I run a small studio. Help me prepare for each day.');}
   await page.waitForTimeout(120);await page.screenshot({path:'.preview/step-'+String(step+1).padStart(2,'0')+'.png'});
   if(step<14){await page.locator('#next').click();await page.waitForFunction(n=>document.querySelector('#where').textContent.startsWith(n+' /'),step+2);}
  }
  const saved=JSON.parse(fs.readFileSync(dir+'/answers'));
  if(saved.daemon_name!=='Nova'||saved.tablet!=='remarkable'||saved.briefing!=='yes')throw Error('Missing answers');
  await page.setViewportSize({width:390,height:844});await page.locator('#prev').click();await page.screenshot({path:'.preview/mobile-priority.png'});
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Mobile overflow');
  if(errors.length)throw Error(errors.join('\n'));
  console.log('PASS 15 steps, real POST persistence, no JS errors, mobile viewport; screenshots .preview/step-01..15.png');
 }finally{if(browser)await browser.close();server.kill();fs.rmSync(dir,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1});
