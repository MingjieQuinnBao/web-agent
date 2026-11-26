// Follow new content only while the reader stays at the bottom.
const controllers = new WeakMap();
export function scrollFollower(scroller, enabled = () => true) {
  if (controllers.has(scroller)) return controllers.get(scroller);
  let following = true, previousTop = scroller.scrollTop, rendering = false;
  const atBottom = () => scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop <= 4;
  scroller.addEventListener('wheel', event => { if (event.deltaY < 0) following = false; }, {passive:true});
  scroller.addEventListener('scroll', () => {
    if (rendering) return;
    const top = scroller.scrollTop;
    if (top < previousTop - 1) following = false;
    else if (atBottom()) following = true;
    previousTop = top;
  }, {passive:true});
  const controller = {
    follow() {
      if (!enabled() || !following || rendering) return;
      scroller.scrollTop = scroller.scrollHeight;
      previousTop = scroller.scrollTop;
    },
    start() { following = true; controller.follow(); },
    capture() { rendering = true; return {top:scroller.scrollTop}; },
    restore(snapshot, reset = false) {
      rendering = false;
      if (reset) following = true;
      if (enabled() && following) controller.follow();
      else { scroller.scrollTop = snapshot.top; previousTop = scroller.scrollTop; }
    },
  };
  controllers.set(scroller,controller);
  return controller;
}
