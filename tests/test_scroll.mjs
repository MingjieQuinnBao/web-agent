import test from 'node:test';
import assert from 'node:assert/strict';
import {scrollFollower} from '../interview_agent/web/static/js/scroll.js';
class Scroller extends EventTarget {
  scrollHeight=2000;clientHeight=500;top=1500;
  get scrollTop(){return this.top;}
  set scrollTop(value){this.top=Math.min(value,Math.max(0,this.scrollHeight-this.clientHeight));}
  scrollTo(value){this.scrollTop=value;this.dispatchEvent(new Event('scroll'));}
  wheelUp(){const event=new Event('wheel');event.deltaY=-100;this.dispatchEvent(event);}
}
test('new chunks follow until the reader scrolls up, then resume at the bottom',()=>{
 const element=new Scroller(), follow=scrollFollower(element);
 element.scrollHeight+=100;follow.follow();assert.equal(element.scrollTop,1600);
 element.wheelUp();element.scrollTo(900);element.scrollHeight+=200;follow.follow();assert.equal(element.scrollTop,900);
 element.scrollTo(1800);element.scrollHeight+=100;follow.follow();assert.equal(element.scrollTop,1900);
});
test('wheel-up pauses before the first scroll event or markdown completion',()=>{
 const element=new Scroller(), follow=scrollFollower(element);
 element.wheelUp();element.scrollHeight+=100;follow.follow();assert.equal(element.scrollTop,1500);
});
test('answer completion preserves the viewport across full message rendering',()=>{
 const element=new Scroller(), follow=scrollFollower(element);
 element.scrollTo(700);
 const view=follow.capture();element.scrollHeight=500;element.scrollTo(0);
 element.scrollHeight=2300;follow.restore(view);
 assert.equal(element.scrollTop,700);
 element.scrollHeight+=100;follow.follow();assert.equal(element.scrollTop,700);
});
test('the auto-scroll preference and switching conversations are respected',()=>{
 const element=new Scroller();let enabled=false;
 const follow=scrollFollower(element,()=>enabled);
 element.scrollTo(400);const view=follow.capture();element.scrollHeight+=100;follow.restore(view);
 assert.equal(element.scrollTop,400);
 enabled=true;follow.restore(follow.capture(),true);assert.equal(element.scrollTop,1600);
});
