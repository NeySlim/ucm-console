// A page the browser restores from its back-forward cache shows what it showed before sign-out:
// it is loaded again, so the session decides what appears.
export function installBackForwardGuard(win = window) {
  const onShow = (event) => {
    if (event.persisted) win.location.reload()
  }
  win.addEventListener('pageshow', onShow)
  return () => win.removeEventListener('pageshow', onShow)
}
