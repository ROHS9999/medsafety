import { useCallback, useEffect, useState } from 'react'
// Runs an API call, gives back {data, error, loading, reload}. Ignores answers that arrive after the screen closed.
export function useFetch(fn, deps = []) {
  const [s, set] = useState({ data: null, error: '', loading: true })
  const run = useCallback(() => {
    let live = true
    set((p) => ({ ...p, loading: true, error: '' }))
    fn().then((data) => live && set({ data, error: '', loading: false }))
      .catch((e) => live && set({ data: null, error: e.message, loading: false }))
    return () => { live = false }
  }, deps) // eslint-disable-line
  useEffect(() => run(), [run])
  return { ...s, reload: run }
}
