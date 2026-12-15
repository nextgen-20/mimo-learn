import React, { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { Box, Eye, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import type { Scene3DObject, Scene3DSpec } from '../types/mimo'

interface Scene3DViewerProps {
  scene: Scene3DSpec | null
  compact?: boolean
}

function isWebGLAvailable(): boolean {
  try {
    const canvas = document.createElement('canvas')
    return !!(
      window.WebGLRenderingContext &&
      (canvas.getContext('webgl2') || canvas.getContext('webgl') || canvas.getContext('experimental-webgl'))
    )
  } catch {
    return false
  }
}

function buildPrimitiveMesh(obj: Scene3DObject): THREE.Object3D {
  const color = new THREE.Color(obj.color || '#7956E8')
  const material = new THREE.MeshStandardMaterial({
    color,
    roughness: 0.35,
    metalness: 0.12,
    emissive: obj.highlight ? color : new THREE.Color('#000000'),
    emissiveIntensity: obj.highlight ? 0.28 : 0,
  })

  if ((obj.primitive === 'bond' || obj.primitive === 'arrow') && obj.from && obj.to) {
    const start = new THREE.Vector3(...obj.from)
    const end = new THREE.Vector3(...obj.to)
    const dir = new THREE.Vector3().subVectors(end, start)
    const len = Math.max(dir.length(), 0.05)
    const group = new THREE.Group()

    if (obj.primitive === 'bond') {
      const geo = new THREE.CylinderGeometry(obj.radius ?? 0.09, obj.radius ?? 0.09, len, 16)
      const mesh = new THREE.Mesh(geo, material)
      mesh.position.copy(start).addScaledVector(dir, 0.5)
      mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize())
      group.add(mesh)
      return group
    }

    // Arrow: shaft + cone tip
    const headLen = Math.min(0.45, len * 0.35)
    const shaftLen = Math.max(len - headLen, 0.05)
    const shaftGeo = new THREE.CylinderGeometry(obj.radius ?? 0.07, obj.radius ?? 0.07, shaftLen, 16)
    const headGeo = new THREE.ConeGeometry((obj.radius ?? 0.07) * 2.4, headLen, 18)
    const unit = dir.clone().normalize()

    const shaft = new THREE.Mesh(shaftGeo, material)
    shaft.position.copy(start).addScaledVector(unit, shaftLen / 2)
    shaft.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), unit)

    const head = new THREE.Mesh(headGeo, material)
    head.position.copy(start).addScaledVector(unit, shaftLen + headLen / 2)
    head.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), unit)

    group.add(shaft, head)
    return group
  }

  let geometry: THREE.BufferGeometry
  switch (obj.primitive) {
    case 'box':
      geometry = new THREE.BoxGeometry(1, 1, 1)
      break
    case 'cylinder':
      geometry = new THREE.CylinderGeometry(obj.radius ?? 0.38, obj.radius ?? 0.38, obj.height ?? 1.2, 24)
      break
    case 'cone':
      geometry = new THREE.ConeGeometry(obj.radius ?? 0.5, obj.height ?? 1.2, 24)
      break
    case 'torus':
      geometry = new THREE.TorusGeometry(obj.radius ?? 0.8, 0.1, 16, 48)
      break
    case 'ring':
      geometry = new THREE.TorusGeometry(obj.radius ?? 1.2, 0.04, 12, 48)
      break
    case 'sphere':
    default:
      geometry = new THREE.SphereGeometry(obj.radius ?? 0.5, 28, 28)
      break
  }

  const mesh = new THREE.Mesh(geometry, material)
  mesh.position.set(...(obj.position || [0, 0, 0]))
  if (obj.rotation) {
    mesh.rotation.set(...obj.rotation)
  } else if (obj.primitive === 'ring') {
    mesh.rotation.x = Math.PI / 2
  }
  if (obj.scale) {
    mesh.scale.set(...obj.scale)
  }
  return mesh
}

export const Scene3DViewer: React.FC<Scene3DViewerProps> = ({ scene, compact = false }) => {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const labelRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null)
  const controlsRef = useRef<OrbitControls | null>(null)
  const targetGoalRef = useRef<{ cam: THREE.Vector3; look: THREE.Vector3 } | null>(null)

  const [webglOk] = useState<boolean>(() => isWebGLAvailable())
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [showLabels, setShowLabels] = useState<boolean>(true)
  const [autoRotate, setAutoRotate] = useState<boolean>(true)

  const labelledObjects = useMemo(
    () => (scene?.objects || []).filter((o) => Boolean(o.label)),
    [scene],
  )

  useEffect(() => {
    setSelectedId(null)
  }, [scene])

  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.autoRotate = autoRotate
    }
  }, [autoRotate])

  useEffect(() => {
    if (!webglOk || !scene || !containerRef.current) return

    const container = containerRef.current
    const width = container.clientWidth || 400
    const height = container.clientHeight || (compact ? 240 : 320)

    const threeScene = new THREE.Scene()
    threeScene.background = new THREE.Color('#F8F7FF')

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100)
    const camPos = scene.camera_position || [0, 1.5, 5.2]
    camera.position.set(camPos[0], camPos[1], camPos[2])
    cameraRef.current = camera

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(width, height)
    container.innerHTML = ''
    container.appendChild(renderer.domElement)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.enableZoom = true
    controls.enablePan = false
    controls.autoRotate = autoRotate
    controls.autoRotateSpeed = 1.1
    const focus = scene.focus_target || [0, 0, 0]
    controls.target.set(focus[0], focus[1], focus[2])
    controls.update()
    controlsRef.current = controls

    const ambient = new THREE.AmbientLight('#ffffff', 0.9)
    const dir1 = new THREE.DirectionalLight('#ffffff', 0.9)
    dir1.position.set(5, 8, 6)
    const dir2 = new THREE.DirectionalLight('#dcd3ff', 0.5)
    dir2.position.set(-5, -3, -4)
    threeScene.add(ambient, dir1, dir2)

    const grid = new THREE.GridHelper(8, 12, '#d8d2f5', '#ece8ff')
    grid.position.y = -2.0
    threeScene.add(grid)

    const objectAnchors: { id: string; anchor: THREE.Vector3 }[] = []
    for (const obj of scene.objects || []) {
      const built = buildPrimitiveMesh(obj)
      threeScene.add(built)
      if (obj.label) {
        const anchor =
          obj.from && obj.to
            ? new THREE.Vector3(
                (obj.from[0] + obj.to[0]) / 2,
                (obj.from[1] + obj.to[1]) / 2,
                (obj.from[2] + obj.to[2]) / 2,
              )
            : new THREE.Vector3(...(obj.position || [0, 0, 0]))
        objectAnchors.push({ id: obj.id, anchor })
      }
    }

    let rafId = 0
    const proj = new THREE.Vector3()

    const animate = () => {
      rafId = requestAnimationFrame(animate)

      if (targetGoalRef.current) {
        camera.position.lerp(targetGoalRef.current.cam, 0.1)
        controls.target.lerp(targetGoalRef.current.look, 0.1)
        if (camera.position.distanceTo(targetGoalRef.current.cam) < 0.05) {
          targetGoalRef.current = null
        }
      }

      controls.update()
      renderer.render(threeScene, camera)

      const w = container.clientWidth || width
      const h = container.clientHeight || height
      for (const item of objectAnchors) {
        const el = labelRefs.current[item.id]
        if (!el) continue
        proj.copy(item.anchor).project(camera)
        if (proj.z > 1) {
          el.style.opacity = '0'
          continue
        }
        const x = (proj.x * 0.5 + 0.5) * w
        const y = (-proj.y * 0.5 + 0.5) * h
        el.style.opacity = '1'
        el.style.transform = `translate(-50%, -120%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`
      }
    }
    animate()

    const resizeObserver = new ResizeObserver(() => {
      if (!containerRef.current) return
      const nw = containerRef.current.clientWidth
      const nh = containerRef.current.clientHeight
      if (nw > 0 && nh > 0) {
        camera.aspect = nw / nh
        camera.updateProjectionMatrix()
        renderer.setSize(nw, nh)
      }
    })
    resizeObserver.observe(container)

    return () => {
      cancelAnimationFrame(rafId)
      resizeObserver.disconnect()
      threeScene.traverse((obj) => {
        if (obj instanceof THREE.Mesh) {
          obj.geometry.dispose()
          if (Array.isArray(obj.material)) {
            obj.material.forEach((m) => m.dispose())
          } else {
            obj.material.dispose()
          }
        }
      })
      controls.dispose()
      renderer.dispose()
      cameraRef.current = null
      controlsRef.current = null
    }
  }, [scene, webglOk, compact])

  const resetCamera = () => {
    if (!scene) return
    const camPos = scene.camera_position || [0, 1.5, 5.2]
    const focus = scene.focus_target || [0, 0, 0]
    targetGoalRef.current = {
      cam: new THREE.Vector3(camPos[0], camPos[1], camPos[2]),
      look: new THREE.Vector3(focus[0], focus[1], focus[2]),
    }
    setSelectedId(null)
  }

  const focusObject = (obj: Scene3DObject) => {
    setSelectedId(obj.id)
    setAutoRotate(false)
    const center =
      obj.from && obj.to
        ? new THREE.Vector3(
            (obj.from[0] + obj.to[0]) / 2,
            (obj.from[1] + obj.to[1]) / 2,
            (obj.from[2] + obj.to[2]) / 2,
          )
        : new THREE.Vector3(...(obj.position || [0, 0, 0]))
    targetGoalRef.current = {
      look: center,
      cam: new THREE.Vector3(center.x + 1.8, center.y + 1.1, center.z + 2.6),
    }
  }

  const zoomStep = (factor: number) => {
    if (!cameraRef.current || !controlsRef.current) return
    const cam = cameraRef.current
    const target = controlsRef.current.target
    const offset = cam.position.clone().sub(target).multiplyScalar(factor)
    if (offset.length() >= 1.5 && offset.length() <= 14) {
      cam.position.copy(target).add(offset)
    }
  }

  if (!scene) {
    return (
      <div className="rounded-2xl border border-[#E6E2F8] bg-[#F8F7FF] p-4 text-center text-xs text-[#77738B]">
        <Box className="mx-auto mb-1.5 h-5 w-5 text-[#A48AF4]" />
        <p className="font-semibold text-[#28243A]">2D Whiteboard Visuals Active</p>
        <p className="mt-0.5">This concept is best explained with 2D equations and diagrams rather than a 3D model.</p>
      </div>
    )
  }

  if (!webglOk) {
    return (
      <div className="rounded-2xl border border-[#E6E2F8] bg-[#F8F7FF] p-4 space-y-2">
        <div className="flex items-center gap-2 text-xs font-bold text-[#7956E8]">
          <Box className="h-4 w-4" /> 3D Scene (2D Summary Fallback — WebGL Unavailable)
        </div>
        <p className="text-sm font-bold text-[#28243A]">{scene.title}</p>
        {scene.description && <p className="text-xs text-[#77738B]">{scene.description}</p>}
        <div className="flex flex-wrap gap-1.5 pt-1">
          {labelledObjects.map((obj) => (
            <span
              key={obj.id}
              className="rounded-lg bg-white px-2.5 py-1 text-xs font-semibold text-[#28243A] border border-[#E6E2F8]"
            >
              {obj.label}
            </span>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="rounded-2xl border border-[#E6E2F8] bg-[#F8F7FF] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 bg-white border-b border-[#EFEBFB]">
        <div className="min-w-0">
          <p className="text-xs font-extrabold text-[#28243A] truncate">{scene.title}</p>
          {scene.description && <p className="text-[11px] text-[#77738B] truncate">{scene.description}</p>}
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => zoomStep(0.8)}
            title="Zoom in"
            className="rounded-lg p-1.5 text-[#77738B] hover:bg-[#F3EFFF] hover:text-[#7956E8]"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => zoomStep(1.25)}
            title="Zoom out"
            className="rounded-lg p-1.5 text-[#77738B] hover:bg-[#F3EFFF] hover:text-[#7956E8]"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowLabels((v) => !v)}
            title="Toggle labels"
            className={`rounded-lg px-2 py-1 text-[11px] font-bold flex items-center gap-1 ${
              showLabels ? 'bg-[#F3EFFF] text-[#7956E8]' : 'text-[#77738B] hover:bg-[#F8F7FF]'
            }`}
          >
            <Eye className="h-3 w-3" /> Labels
          </button>
          <button
            type="button"
            onClick={resetCamera}
            title="Reset 3D view"
            className="rounded-lg px-2 py-1 text-[11px] font-bold text-[#77738B] hover:bg-[#F3EFFF] hover:text-[#7956E8] flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" /> Reset
          </button>
        </div>
      </div>

      <div style={{ position: 'relative', width: '100%', height: compact ? 240 : 340 }}>
        <div ref={containerRef} style={{ width: '100%', height: '100%', cursor: 'grab' }} />
        {showLabels && (
          <div style={{ pointerEvents: 'none', position: 'absolute', inset: 0, overflow: 'hidden' }}>
            {labelledObjects.map((obj) => (
              <div
                key={obj.id}
                ref={(el) => {
                  labelRefs.current[obj.id] = el
                }}
                style={{
                  position: 'absolute',
                  left: 0,
                  top: 0,
                  borderRadius: 8,
                  padding: '2px 8px',
                  fontSize: 11,
                  fontWeight: 700,
                  boxShadow: '0 2px 6px rgba(0,0,0,0.08)',
                  background: selectedId === obj.id ? '#7956E8' : 'rgba(255,255,255,0.92)',
                  color: selectedId === obj.id ? '#ffffff' : '#28243A',
                  border: selectedId === obj.id ? 'none' : '1px solid #E6E2F8',
                  whiteSpace: 'nowrap',
                }}
              >
                {obj.label}
              </div>
            ))}
          </div>
        )}
        <div
          style={{
            pointerEvents: 'none',
            position: 'absolute',
            bottom: 8,
            right: 8,
            borderRadius: 999,
            background: 'rgba(255,255,255,0.88)',
            padding: '2px 10px',
            fontSize: 10,
            fontWeight: 600,
            color: '#77738B',
          }}
        >
          Drag to rotate · Scroll to zoom
        </div>
      </div>

      {labelledObjects.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 px-3 py-2 bg-white border-t border-[#EFEBFB]">
          <span className="text-[10px] font-bold uppercase tracking-wider text-[#77738B] mr-1">Focus:</span>
          {labelledObjects.map((obj) => (
            <button
              key={obj.id}
              type="button"
              onClick={() => focusObject(obj)}
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold transition ${
                selectedId === obj.id
                  ? 'bg-[#7956E8] text-white'
                  : 'bg-[#F8F7FF] text-[#28243A] hover:bg-[#EDE8FF] hover:text-[#7956E8]'
              }`}
            >
              {obj.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
