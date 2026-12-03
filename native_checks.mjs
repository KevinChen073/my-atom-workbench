import { expect } from '@playwright/test'

export async function checkStep(page, [op, name, value, expected]) {
  const text = () => page.getByText(name, {exact: true}).first()
  const button = () => page.getByRole('button', {name, exact: true})
  const field = () => page.getByLabel(name, {exact: true})
  const locator = () => page.locator(name)
  switch (op) {
    case 'T': return expect(text()).toBeVisible()
    case 'H': return expect(text()).toBeHidden()
    case 'B': return button().click()
    case 'D': return expect(button()).toBeDisabled()
    case 'C': return field().click()
    case 'F': return field().fill(value)
    case 'VALUE': return expect(field()).toHaveValue(value)
    case 'NOFIELD': return expect(field()).toBeHidden()
    case 'SELECT': return field().selectOption({label:value})
    case 'R': return page.reload()
    case 'K': return page.keyboard.press(name)
    case 'W': return page.setViewportSize({width:Number(name),height:800})
    case 'COUNT': return expect(locator()).toHaveCount(Number(value))
    case 'ORDER': return expect(locator()).toHaveText(value.split(','))
    case 'ATTR': return expect(locator()).toHaveAttribute(value,expected)
    case 'CSS': return expect(locator()).toHaveCSS(value,expected)
    case 'ID': return page.getByTestId(name).click()
    case 'DRAG': {
      const board=page.getByTestId('board')
      await board.scrollIntoViewIfNeeded()
      const box=await board.boundingBox()
      if(!box)throw Error('board has no visible bounds')
      const [x1,y1,x2,y2]=name.split(',').map(Number)
      await page.mouse.move(box.x+x1,box.y+y1)
      await page.mouse.down()
      await page.mouse.move(box.x+x2,box.y+y2,{steps:8})
      return page.mouse.up()
    }
    case 'SCROLL': {
      const pane=page.getByTestId(name)
      await pane.evaluate(el=>el.scrollTop=el.scrollHeight)
      return expect.poll(()=>pane.evaluate(el=>el.scrollTop)).toBeGreaterThan(0)
    }
    case 'ROWS':
    case 'VISORDER': {
      const positions=()=>locator().evaluateAll(elements=>elements.map(el=>{
        const rect=el.getBoundingClientRect()
        return {x:rect.left,y:Math.round(rect.top),text:el.textContent.trim(),width:rect.width}
      }).filter(item=>item.width>0))
      if(op==='VISORDER')
        return expect.poll(async()=>(await positions()).sort((a,b)=>a.x-b.x).map(x=>x.text)).toEqual(value.split(','))
      return expect.poll(async()=>{
        const rows=new Map()
        for(const item of await positions())rows.set(item.y,(rows.get(item.y)||0)+1)
        return [...rows.entries()].sort(([a],[b])=>a-b).map(([,count])=>count)
      }).toEqual(value.split(',').map(Number))
    }
    default: throw Error('Unknown browser assertion: '+op)
  }
}
