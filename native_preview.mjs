// A fresh browser per trial. A one-use preview URL is read only from stdin.
import { readFileSync } from 'node:fs'
import { checkStep } from './native_checks.mjs'
import { chromium, expect } from '@playwright/test'
const chunks=[]
for await (const chunk of process.stdin) chunks.push(chunk)
const {url,task,replayAssets}=JSON.parse(Buffer.concat(chunks).toString('utf8'))
const origin=new URL(url).origin
const result={status:'unverified',checks:[]}
let browser,page,step='launch'
try {
  browser=await chromium.launch({headless:true,chromiumSandbox:process.env.BENCH_HOST_ISOLATED!=='1',
    args:process.platform==='win32'?['--disable-gpu','--in-process-gpu']:[]})
  const ctx=await browser.newContext({serviceWorkers:'block'})
  await ctx.route('**/*',route=>{
    const u=new URL(route.request().url())
    if(u.origin!==origin || !u.pathname.startsWith('/preview/'))return route.abort()
    if(!replayAssets)return route.continue()
    const asset=replayAssets[u.pathname]
    return asset?route.fulfill({contentType:asset.mime,body:asset.body}):route.abort()
  })
  page=await ctx.newPage();page.setDefaultTimeout(3500)
  step='open preview'
  const response=await page.goto(url,{waitUntil:'networkidle',timeout:20000})
  result.http=response.status()
  if(!response.ok())throw Error('preview HTTP error')
  await expect(page.locator('#root')).not.toBeEmpty({timeout:5000})
  result.checks.push('preview renders')
  const btn=(rx)=>page.getByRole('button',{name:rx}).first()
  const text=rx=>page.getByText(rx).first()
  const mark=async(label,action)=>{step=label;await action();result.checks.push(label)}
  if(task==='counter'||task==='counter_undo'){
    const count=n=>new RegExp('当前计数[：:\\s]*'+n+'(?!\\d)')
    const has=async n=>{
      const body=(await page.locator('#root').innerText()).replace(/\s+/g,' ')
      if(!count(n).test(body))await expect(text(new RegExp('^'+n+'$'))).toBeVisible()
    }
    await mark('initial zero',()=>has(0))
    await mark('increment',async()=>{await btn(/加一/).click();await has(1)})
    if(task==='counter_undo')await mark('undo once',async()=>{await btn(/撤销/).click();await has(0);await expect(btn(/撤销/)).toBeDisabled();await btn(/加一/).click()})
    await mark('reload retains count',async()=>{await page.reload();await has(1)})
    await mark('decrement and reset',async()=>{await btn(/减一/).click();await has(0);await btn(/减一/).click();await has(-1);await btn(/归零/).click();await has(0)})
  }else if(task==='solar'){
    await mark('week',async()=>{await btn(/周/).click();await expect(text(/28\s*kWh/i)).toBeVisible()})
    await mark('day',async()=>{await btn(/日/).click();await expect(text(/4\s*kWh/i)).toBeVisible()})
  }else if(task==='pomodoro_todo'){
    const title='本地验收任务471'
    await mark('add task',async()=>{await page.locator('input:not([type]),input[type=text]').first().fill(title);await btn(/添加|新增|新建|加入/).click();await expect(text(new RegExp(title))).toBeVisible()})
    await mark('reload retains task',async()=>{await page.reload();await expect(text(new RegExp(title))).toBeVisible()})
  }else if(task==='elder_clicker'){
    await mark('select demo round',async()=>{const demo=text(/10\s*秒.*演示|演示.*10\s*秒/);await demo.click()})
    const target=btn(/点击老爷爷|点击老头|老爷爷|爷爷角色/)
    await mark('start round',async()=>{
      if(!await target.isVisible())await btn(/开始/).click()
      await expect(target).toBeVisible()
    })
    await mark('click scores',async()=>{await target.click();await expect(page.locator('#root')).toContainText(/(?:得分|分数)[：:\s]*1/)})
    await mark('round ends with one point',async()=>{
      await expect(text(/回合结束/)).toBeVisible({timeout:15000})
      await expect(page.locator('#root')).toContainText(/本轮分数[：:\s]*1/)
    })
  }else if(task==='mobile_ordering'){
    await mark('add product',async()=>{await btn(/加入购物车|加入|加购|添加|^\+$/).click()})
    await mark('view cart',async()=>{
      const showCart=btn(/购物车|查看购物车/)
      if(await showCart.isVisible())await showCart.click()
      await expect(page.locator('#root')).toContainText(/(?:合计|总计)[：:\s]*[1-9]\d*\s*元/)
    })
    await mark('submit order',async()=>{
      await page.getByRole('textbox',{name:/取餐姓名/}).fill('试跑顾客')
      await btn(/提交订单/).click()
      await expect(text(/下单成功/)).toBeVisible()
    })
    await mark('reload retains order',async()=>{
      await page.reload()
      await btn(/我的订单/).click()
      await expect(text(/试跑顾客/)).toBeVisible()
    })
  }else{
    const catalog=readFileSync(new URL('./dataset/myatom/v2/cases.jsonl',import.meta.url),'utf8')
    const item=catalog.trim().split(/\r?\n/).map(line=>JSON.parse(line)).find(row=>row.task===task)
    if(!item?.checks?.length)throw Error('No browser acceptance defined')
    for(const rule of item.checks)await mark(rule.join(' '),()=>checkStep(page,rule))
  }
  result.status='sample_checks_passed'
} catch(e) {
  result.status=result.checks.length?'check_incomplete':'preview_unverified'
  result.stopped_at=step;result.error_type=e.name
  if(page)result.visible_controls=await page.locator('button:visible').evaluateAll(items=>items.slice(0,24).map(el=>(el.getAttribute('aria-label')||el.textContent).trim().slice(0,48))).catch(()=>[])
} finally {if(browser)await browser.close()}
console.log(JSON.stringify(result))
