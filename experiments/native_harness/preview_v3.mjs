// A fresh browser per trial. A one-use preview URL is read only from stdin.
import { readFileSync } from 'node:fs'
import { checkStep as standardStep } from '../../native_checks.mjs'
import { chromium, expect } from '@playwright/test'
// Only accept values displayed in the target row/cell or in one short status element.
async function cellValue(cell) {
  if (!await cell.isVisible()) return null
  const editors=cell.locator('input:visible:not([type=hidden]), textarea:visible')
  if(await editors.count() === 1) return editors.inputValue()
  return (await cell.innerText()).trim()
}
async function checkStep(page, rule) {
  const [op,name,value]=rule
  if(op==='T' && ['早班','晚班','机动班'].includes(name) && task==='insert-row') {
    return expect.poll(async()=>Promise.all((await page.locator('tbody td').all()).map(cellValue))).toContain(name)
  }
  if(op==='ORDER' && task==='insert-column' && name==='tbody td') {
    return expect.poll(async()=>Promise.all((await page.locator('tbody tr').first().locator('td').all()).map(cellValue))).toEqual(value.split(','))
  }
  if(op==='T' && /^(结果|记忆|当前) /.test(name)) {
    const [label,expected]=name.split(' ')
    return expect.poll(()=>page.locator('#root *:visible').evaluateAll((els,[label,expected])=>
      els.some(el=>el.childElementCount<=4 && el.getBoundingClientRect().width>0 &&
        el.innerText?.replace(/[：:\s]/g,'')===label+expected),[label,expected])).toBe(true)
  }
  return standardStep(page,rule)
}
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
    const target=btn(/点击[^，。]{0,10}(?:爷爷|老头)(?:得分)?|^老爷爷$|爷爷角色/)
    await mark('start round',async()=>{
      if(!await target.isVisible())await btn(/开始/).click()
      await expect(target).toBeVisible()
    })
    await mark('click scores',async()=>{await target.click();await expect(page.locator('#root')).toContainText(/(?:本轮(?:得分|分数)?|得分|分数)[：:\s]*1(?!\d)/)})
    await mark('round ends with one point',async()=>{
      await expect(text(/回合结束|本轮结束/)).toBeVisible({timeout:15000})
      await expect(page.locator('#root')).toContainText(/(?:本轮分数|本轮得分|本轮结束，得分)[：:\s]*1(?!\d)/)
    })
  }else if(task==='mobile_ordering'){
    await mark('add product',async()=>{await btn(/加入购物车|加入|加购|添加|增加 |^\+$/).click()})
    await mark('view cart',async()=>{
      const showCart=btn(/购物车|查看购物车/)
      if(await showCart.isVisible())await showCart.click()
      await expect(page.locator('#root')).toContainText(/(?:合计|总计|总价)(?:（[^）]*）)?[：:\s]*(?:[¥￥]\s*)?[1-9]\d*(?:\.\d+)?(?:\s*元)?/)
    })
    await mark('submit order',async()=>{
      await page.getByRole('textbox',{name:/取餐姓名/}).fill('试跑顾客')
      await btn(/提交订单/).click()
      await expect(text(/下单成功/)).toBeVisible()
    })
    await mark('reload retains order',async()=>{
      await page.reload()
      const tab=btn(/我的订单|^订单(?:\s*\d+)?$|订单历史/);await tab.click()
      const expand=page.getByRole('button',{name:/展开|查看明细|查看详情/}).first()
      if(!await text(/试跑顾客/).isVisible() && await expand.isVisible())await expand.click()
      if(!await text(/试跑顾客/).isVisible()){
        const orderRow=page.getByRole('listitem').filter({hasText:/D\d{10,}/}).first()
        if(await orderRow.isVisible())await orderRow.click()
      }
      await expect(text(/试跑顾客/)).toBeVisible()
    })
  }else{
    const catalog=readFileSync(new URL('../../dataset/myatom/v2/cases.jsonl',import.meta.url),'utf8')
    const extra=readFileSync(new URL('../../dataset/myatom/v3/extra.jsonl',import.meta.url),'utf8')
    const item=(catalog.trim()+'\n'+extra.trim()).trim().split(/\r?\n/).map(line=>JSON.parse(line)).find(row=>row.task===task)
    if(!item?.checks?.length)throw Error('No browser acceptance defined')
    const rules=[...item.checks]
    if(task==='bulletin'){
      rules.splice(4,0,['NOFIELD','标题'])
      rules.push(['B','新建公告'],['VALUE','标题',''],['VALUE','正文',''])
    }
    for(const rule of rules){
      if(task==='insert-row' && rule[0]==='ORDER'){
        await mark('shift names by table row',async()=>{
          const rows=page.locator('tbody tr')
          await expect(rows).toHaveCount(3)
          const shifts=['早班','机动班','晚班']
          for(let i=0;i<3;i++)await expect.poll(async()=>Promise.all((await rows.nth(i).getByRole('cell').all()).map(cellValue))).toContain(shifts[i])
          await expect(page.getByText('顺序 早班、机动班、晚班',{exact:true})).toBeVisible()
        })
      }else await mark(rule.join(' '),()=>checkStep(page,rule))
    }
  }
  result.status='sample_checks_passed'
} catch(e) {
  result.status=result.checks.length?'check_incomplete':'preview_unverified'
  result.stopped_at=step;result.error_type=e.name
  result.detail=String(e.message).replace(/\u001b\[[0-9;]*m/g,'').replace(/https?:\/\/[^ ]+/g,'[url]').slice(0,650)
  if(page) {
    result.visible_text=(await page.locator('#root').innerText().catch(()=>'' )).slice(0,900)
    result.form_fields=await page.locator('input:visible,textarea:visible').evaluateAll(xs=>xs.slice(0,8).map(x=>({type:x.type,aria:x.getAttribute('aria-label'),placeholder:x.placeholder,labels:[...(x.labels||[])].map(y=>y.innerText.slice(0,60))}))).catch(()=>[])
  }
  if(page)result.visible_controls=await page.locator('button:visible').evaluateAll(items=>items.slice(0,24).map(el=>(el.getAttribute('aria-label')||el.textContent).trim().slice(0,48))).catch(()=>[])
} finally {if(browser)await browser.close()}
console.log(JSON.stringify(result))
