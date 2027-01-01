import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import * as THREE from 'three'
import { CSS3DObject, CSS3DRenderer } from 'three/addons/renderers/CSS3DRenderer.js'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import gsap from 'gsap'

function devicePlate(width: number, height: number, depth: number, radius: number) {
  // A thin rounded box clamps its corner radius to half its depth. Extruding a
  // rounded silhouette preserves the wider corners of an actual phone body.
  const x = -width / 2,
    y = -height / 2
  const shape = new THREE.Shape()
  shape.moveTo(x + radius, y)
  shape.lineTo(x + width - radius, y)
  shape.quadraticCurveTo(x + width, y, x + width, y + radius)
  shape.lineTo(x + width, y + height - radius)
  shape.quadraticCurveTo(x + width, y + height, x + width - radius, y + height)
  shape.lineTo(x + radius, y + height)
  shape.quadraticCurveTo(x, y + height, x, y + height - radius)
  shape.lineTo(x, y + radius)
  shape.quadraticCurveTo(x, y, x + radius, y)
  shape.closePath()
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth,
    steps: 1,
    curveSegments: 16,
    bevelEnabled: true,
    bevelSegments: 3,
    bevelThickness: Math.min(depth / 4, 0.025),
    bevelSize: Math.min(depth / 4, 0.025),
  })
  geometry.translate(0, 0, -depth / 2)
  return geometry
}

export default function ThreeDevice({
  children,
  active,
  stopped,
}: {
  children: ReactNode
  active: boolean
  stopped: boolean
}) {
  const host = useRef<HTMLDivElement>(null)
  const [screen] = useState(() => {
    const node = document.createElement('div')
    node.className = 'three-screen'
    node.style.width = '240px'
    node.style.height = '350px'
    return node
  })
  const [ready, setReady] = useState(false)
  const model = useRef<{ group: THREE.Group; render: () => void; reduced: MediaQueryList } | null>(
    null,
  )
  const state = useRef({ active, stopped })
  state.current = { active, stopped }

  useEffect(() => {
    const container = host.current!
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('webgl2', {
      antialias: true,
      alpha: true,
      powerPreference: 'low-power',
    })
    if (!context) return // The same accessible HTML remains as the CSS fallback.
    let renderer: THREE.WebGLRenderer
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        context,
        alpha: true,
        antialias: true,
        powerPreference: 'low-power',
      })
    } catch {
      return
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5))
    renderer.setClearColor(0x000000, 0)
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.25
    canvas.setAttribute('aria-hidden', 'true')
    canvas.className = 'webgl-device-canvas'
    const htmlRenderer = new CSS3DRenderer()
    htmlRenderer.domElement.className = 'css-device-layer'
    const scene = new THREE.Scene()
    const htmlScene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 100)
    camera.position.set(0, 0.02, 7.15)
    const environment = new RoomEnvironment()
    const generator = new THREE.PMREMGenerator(renderer)
    const environmentMap = generator.fromScene(environment, 0.04)
    scene.environment = environmentMap.texture
    environment.dispose()
    generator.dispose()
    scene.add(new THREE.HemisphereLight(0xfff2e7, 0x202332, 2))
    const key = new THREE.DirectionalLight(0xffffff, 4)
    key.position.set(-4, 5, 6)
    scene.add(key)
    const rim = new THREE.DirectionalLight(0xffc3a2, 2.7)
    rim.position.set(4, 1, -3)
    scene.add(rim)

    const phone = new THREE.Group()
    const htmlPhone = new THREE.Group()
    phone.position.set(0.22, 0.02, 0)
    phone.rotation.set(0.09, -0.25, -0.065)
    scene.add(phone)
    htmlScene.add(htmlPhone)
    const body = new THREE.Mesh(
      devicePlate(2.6, 3.78, 0.22, 0.3),
      new THREE.MeshStandardMaterial({ color: 0x858187, metalness: 0.88, roughness: 0.24 }),
    )
    phone.add(body)
    const bezel = new THREE.Mesh(
      devicePlate(2.52, 3.7, 0.045, 0.28),
      new THREE.MeshStandardMaterial({ color: 0x161820, metalness: 0.4, roughness: 0.23 }),
    )
    bezel.position.z = 0.12
    phone.add(bezel)
    for (const [x, y, height] of [
      [-1.31, 0.65, 0.34],
      [-1.31, 0.12, 0.34],
      [1.31, 0.4, 0.54],
    ]) {
      const button = new THREE.Mesh(
        new RoundedBoxGeometry(0.035, height, 0.07, 3, 0.015),
        new THREE.MeshStandardMaterial({ color: 0xb5adb1, metalness: 0.9, roughness: 0.22 }),
      )
      button.position.set(x, y, 0)
      phone.add(button)
    }
    const screenObject = new CSS3DObject(screen)
    screenObject.scale.setScalar(0.01)
    screenObject.position.z = 0.155
    htmlPhone.add(screenObject)

    // Procedural contact shadow and machined plinth: no external models or textures.
    const shadowCanvas = document.createElement('canvas')
    shadowCanvas.width = shadowCanvas.height = 128
    const shadowContext = shadowCanvas.getContext('2d')!
    const gradient = shadowContext.createRadialGradient(64, 64, 8, 64, 64, 64)
    gradient.addColorStop(0, 'rgba(0,0,0,.6)')
    gradient.addColorStop(1, 'rgba(0,0,0,0)')
    shadowContext.fillStyle = gradient
    shadowContext.fillRect(0, 0, 128, 128)
    const shadowTexture = new THREE.CanvasTexture(shadowCanvas)
    const shadow = new THREE.Mesh(
      new THREE.PlaneGeometry(6, 3),
      new THREE.MeshBasicMaterial({ map: shadowTexture, transparent: true, depthWrite: false }),
    )
    shadow.rotation.x = -Math.PI / 2
    shadow.position.set(0.2, -2.04, 0)
    scene.add(shadow)
    const plinth = new THREE.Mesh(
      new THREE.CylinderGeometry(1.86, 1.94, 0.09, 64),
      new THREE.MeshStandardMaterial({ color: 0x30313a, metalness: 0.65, roughness: 0.38 }),
    )
    plinth.position.set(0.2, -2.11, 0)
    scene.add(plinth)
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.94, 0.009, 8, 100),
      new THREE.MeshStandardMaterial({ color: 0xab8b7c, metalness: 0.9, roughness: 0.3 }),
    )
    ring.rotation.x = Math.PI / 2
    ring.position.set(0.2, -2.06, 0)
    scene.add(ring)

    container.append(canvas, htmlRenderer.domElement)
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    const parent = container.closest('.scene')!
    const pointer = { x: 0, y: 0 }
    let visible = true
    let disposed = false
    const render = () => {
      if (disposed) return
      htmlPhone.position.copy(phone.position)
      htmlPhone.quaternion.copy(phone.quaternion)
      renderer.render(scene, camera)
      if (!canvas.dataset.rendered && renderer.info.render.calls > 0)
        canvas.dataset.rendered = 'true'
      htmlRenderer.render(htmlScene, camera)
    }
    const resize = () => {
      const width = container.clientWidth,
        height = container.clientHeight
      if (!width || !height) return
      camera.aspect = width / height
      camera.updateProjectionMatrix()
      renderer.setSize(width, height, false)
      htmlRenderer.setSize(width, height)
      render()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(container)
    const frame = (time: number) => {
      if (!visible || document.hidden) return
      const base = state.current.active ? -0.11 : -0.25
      const targetY = base + pointer.x * 0.16
      const targetX = 0.06 - pointer.y * 0.1
      phone.rotation.y += (targetY - phone.rotation.y) * 0.055
      phone.rotation.x += (targetX - phone.rotation.x) * 0.055
      phone.position.y = 0.02 + Math.sin(time * 0.00065) * 0.028
      render()
    }
    const sync = () => {
      const animate = visible && !document.hidden && !reduced.matches
      container.dataset.motion = animate ? 'running' : 'static'
      renderer.setAnimationLoop(animate ? frame : null)
      if (!animate) {
        pointer.x = pointer.y = 0
        phone.position.y = 0.02
        render()
      }
    }
    const intersection = new IntersectionObserver(
      (entries) => {
        visible = entries[0].isIntersecting
        sync()
      },
      { threshold: 0.01 },
    )
    intersection.observe(parent)
    const move = (event: Event) => {
      const input = event as PointerEvent
      if (reduced.matches || input.pointerType !== 'mouse') return
      const bounds = parent.getBoundingClientRect()
      pointer.x = (input.clientX - bounds.left) / bounds.width - 0.5
      pointer.y = (input.clientY - bounds.top) / bounds.height - 0.5
    }
    const leave = () => {
      pointer.x = pointer.y = 0
    }
    const lost = (event: Event) => {
      event.preventDefault()
      renderer.setAnimationLoop(null)
      setReady(false)
    }
    parent.addEventListener('pointermove', move)
    parent.addEventListener('pointerleave', leave)
    canvas.addEventListener('webglcontextlost', lost)
    document.addEventListener('visibilitychange', sync)
    reduced.addEventListener('change', sync)
    model.current = { group: phone, render, reduced }
    resize()
    sync()
    setReady(true)
    return () => {
      disposed = true
      renderer.setAnimationLoop(null)
      observer.disconnect()
      intersection.disconnect()
      parent.removeEventListener('pointermove', move)
      parent.removeEventListener('pointerleave', leave)
      canvas.removeEventListener('webglcontextlost', lost)
      document.removeEventListener('visibilitychange', sync)
      reduced.removeEventListener('change', sync)
      gsap.killTweensOf(phone.rotation)
      gsap.killTweensOf(phone.position)
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          object.geometry.dispose()
          const materials = Array.isArray(object.material) ? object.material : [object.material]
          materials.forEach((material) => material.dispose())
        }
      })
      shadowTexture.dispose()
      environmentMap.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
      htmlRenderer.domElement.remove()
      model.current = null
    }
  }, [screen])

  useEffect(() => {
    const current = model.current
    if (!current) return
    if (current.reduced.matches) {
      current.group.rotation.z = stopped ? 0.02 : -0.065
      current.render()
      return
    }
    const tween = gsap.to(current.group.rotation, {
      z: stopped ? 0.035 : active ? -0.025 : -0.065,
      duration: 0.8,
      ease: 'power3.out',
      onUpdate: current.render,
    })
    return () => {
      tween.kill()
    }
  }, [active, stopped, ready])

  return (
    <div ref={host} className="three-device" data-ready={ready} aria-label="Message preview">
      {ready ? (
        createPortal(children, screen)
      ) : (
        <div className="phone">
          <div className="phone-edge" />
          {children}
        </div>
      )}
    </div>
  )
}
