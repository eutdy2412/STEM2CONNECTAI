export function scrollBehaviorForMotion(reducedMotion) {
  return reducedMotion ? "instant" : "smooth";
}
