import { useEffect, useRef, type RefObject } from 'react'
import gsap from 'gsap'
import Lenis from 'lenis'

export function useMotion(
  root: RefObject<HTMLDivElement | null>,
  status: string,
  modalOpen: boolean,
) {
  const scrolling = useRef<Lenis | null>(null)
  useEffect(() => {
    const media = gsap.matchMedia()
    media.add('(prefers-reduced-motion: no-preference)', () => {
      const context = gsap.context(() => {
        gsap.from(['.intro', '.playground', '.experience-footer'], {
          y: 17,
          duration: 0.7,
          stagger: 0.09,
          ease: 'power3.out',
          clearProps: 'transform,opacity',
        })
      }, root)
      // Preserve native phone/touch scrolling. Lenis enhances wheel scrolling.
      const lenis = window.matchMedia('(pointer: fine)').matches
        ? new Lenis({
            autoRaf: false,
            duration: 0.95,
            smoothWheel: true,
            syncTouch: false,
            anchors: true,
            prevent: (node) => Boolean(node.closest('dialog,[data-lenis-prevent]')),
          })
        : null
      scrolling.current = lenis
      if (root.current) root.current.dataset.scrollEngine = lenis ? 'lenis' : 'native'
      const tick = (time: number) => lenis?.raf(time * 1000)
      const visibility = () => {
        gsap.ticker.remove(tick)
        if (document.visibilityState === 'visible') gsap.ticker.add(tick)
      }
      if (lenis) {
        visibility()
        document.addEventListener('visibilitychange', visibility)
      }
      return () => {
        context.revert()
        gsap.ticker.remove(tick)
        lenis?.destroy()
        scrolling.current = null
        document.removeEventListener('visibilitychange', visibility)
      }
    })
    media.add('(prefers-reduced-motion: reduce)', () => {
      if (root.current) root.current.dataset.scrollEngine = 'native'
    })
    return () => media.revert()
  }, [root])

  useEffect(() => {
    if (modalOpen) scrolling.current?.stop()
    else scrolling.current?.start()
  }, [modalOpen])

  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const context = gsap.context(() => {
      const messages = root.current?.querySelectorAll(
        '.message-bubble,.customer-bubble,.outcome-card',
      )
      if (messages?.length)
        gsap.fromTo(
          messages,
          { y: 12, scale: 0.97 },
          {
            y: 0,
            scale: 1,
            duration: 0.45,
            stagger: 0.08,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
          },
        )
      gsap.fromTo(
        '.reminder-card',
        { y: status === 'idle' ? 0 : 8 },
        { y: 0, duration: 0.6, ease: 'power3.out', clearProps: 'translate' },
      )
    }, root)
    return () => context.revert()
  }, [root, status])
}
