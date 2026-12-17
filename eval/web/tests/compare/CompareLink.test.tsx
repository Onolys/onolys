// @vitest-environment jsdom
import { cleanup, fireEvent, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { currentLocation, render } from 'tests/helpers/testRender';
import { EvalLink, useEvalNavigate } from '@/compare/CompareLink';
afterEach(cleanup);
it('navigates in the router on ordinary activation and leaves modified clicks to the browser',()=>{
 render(<EvalLink state={{runs:['r1','r2'],view:'compare'}}>Compare</EvalLink>);
 const link=screen.getByRole('link');expect(link.getAttribute('href')).toContain('runs=r1%2Cr2');
 for(const modifier of ['ctrlKey','metaKey','altKey','shiftKey']){
  const event=new MouseEvent('click',{bubbles:true,cancelable:true,button:0,[modifier]:true});fireEvent(link,event);expect(event.defaultPrevented).toBe(false);
 }
 const middle=new MouseEvent('click',{bubbles:true,cancelable:true,button:1});fireEvent(link,middle);expect(middle.defaultPrevented).toBe(false);
 expect(currentLocation()).toBe('/');
 const click=new MouseEvent('click',{bubbles:true,cancelable:true,button:0});fireEvent(link,click);
 expect(click.defaultPrevented).toBe(true);
 expect(currentLocation()).toBe('/?view=compare&runs=r1%2Cr2&tab=overview'.replace('&tab=overview',''));
});
it('keeps compare drill-down state and unrelated query parameters when navigating programmatically',()=>{
 function Go(){const navigate=useEvalNavigate();return <button onClick={()=>navigate({runs:['r1','r2'],view:'compare',tab:'lines',codes:{human:'sr',r2:'cr'},session:'s1',turn:'t3',only:'disagree'})}>go</button>;}
 render(<Go/>,{route:'/?keep=1&run=old'});
 fireEvent.click(screen.getByRole('button',{name:'go'}));
 const query=new URLSearchParams(currentLocation().split('?')[1]);
 expect([query.get('view'),query.get('session'),query.get('runs'),query.get('codes'),query.get('keep'),query.has('run')]).toEqual(['compare','s1','r1,r2','human:sr,r2:cr','1',false]);
});
