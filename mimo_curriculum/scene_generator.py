"""Validated 3D scene generator using safe Three.js primitives."""

from typing import Optional
from mimo_curriculum.whiteboard_schema import validate_scene_3d


def build_subject_scene_3d(
    subject: str,
    chapter: str,
    topic: str = "",
    ai_scene_spec: Optional[dict] = None,
) -> Optional[dict]:
    """Validate AI-provided 3D scene or build deterministic subject-appropriate 3D primitives."""
    if isinstance(ai_scene_spec, dict) and ai_scene_spec.get("objects"):
        validated = validate_scene_3d(ai_scene_spec)
        if validated:
            return validated

    text = f"{subject} {chapter} {topic}".lower()

    # Chemistry: Water / Air & Water / Molecules / Atoms
    if any(k in text for k in ("water", "h2o", "air and water", "molecule", "chemical")):
        if "co2" in text or "carbon dioxide" in text:
            return validate_scene_3d({
                "scene_type": "molecule",
                "title": "Carbon Dioxide (CO₂) Molecule",
                "caption": "Linear molecule: 1 Carbon atom bonded to 2 Oxygen atoms.",
                "camera_position": [0, 1.8, 5.2],
                "objects": [
                    {"id": "c", "primitive": "sphere", "label": "Carbon (C)", "position": [0, 0, 0], "scale": [0.75, 0.75, 0.75], "color": "#28243A", "highlighted": True},
                    {"id": "o1", "primitive": "sphere", "label": "Oxygen (O)", "position": [-1.8, 0, 0], "scale": [0.65, 0.65, 0.65], "color": "#EF4444"},
                    {"id": "o2", "primitive": "sphere", "label": "Oxygen (O)", "position": [1.8, 0, 0], "scale": [0.65, 0.65, 0.65], "color": "#EF4444"},
                    {"id": "b1", "primitive": "bond", "label": "Double Bond", "start": [-1.8, 0, 0], "end": [0, 0, 0], "color": "#94A3B8"},
                    {"id": "b2", "primitive": "bond", "label": "Double Bond", "start": [0, 0, 0], "end": [1.8, 0, 0], "color": "#94A3B8"},
                ],
            })
        return validate_scene_3d({
            "scene_type": "molecule",
            "title": "Water (H₂O) Molecule",
            "caption": "Bent molecule: 1 Oxygen atom bonded to 2 Hydrogen atoms (~104.5°).",
            "camera_position": [0, 1.8, 5.0],
            "objects": [
                {"id": "o", "primitive": "sphere", "label": "Oxygen (O)", "position": [0, 0.3, 0], "scale": [0.82, 0.82, 0.82], "color": "#EF4444", "highlighted": True},
                {"id": "h1", "primitive": "sphere", "label": "Hydrogen (H)", "position": [-1.35, -0.65, 0], "scale": [0.52, 0.52, 0.52], "color": "#3B82F6"},
                {"id": "h2", "primitive": "sphere", "label": "Hydrogen (H)", "position": [1.35, -0.65, 0], "scale": [0.52, 0.52, 0.52], "color": "#3B82F6"},
                {"id": "b1", "primitive": "bond", "label": "O-H Bond", "start": [0, 0.3, 0], "end": [-1.35, -0.65, 0], "color": "#94A3B8"},
                {"id": "b2", "primitive": "bond", "label": "O-H Bond", "start": [0, 0.3, 0], "end": [1.35, -0.65, 0], "color": "#94A3B8"},
            ],
        })

    if any(k in text for k in ("atom", "electron", "proton", "bohr")):
        return validate_scene_3d({
            "scene_type": "atom",
            "title": "Atomic Structure Model",
            "caption": "Central nucleus (protons + neutrons) surrounded by electron shells.",
            "camera_position": [0, 2.5, 5.5],
            "objects": [
                {"id": "nuc", "primitive": "sphere", "label": "Nucleus (p⁺ + n⁰)", "position": [0, 0, 0], "scale": [0.7, 0.7, 0.7], "color": "#EF4444", "highlighted": True},
                {"id": "shell1", "primitive": "torus", "label": "K-Shell", "position": [0, 0, 0], "rotation": [1.1, 0.3, 0], "scale": [1.6, 1.6, 0.12], "color": "#7956E8"},
                {"id": "shell2", "primitive": "torus", "label": "L-Shell", "position": [0, 0, 0], "rotation": [-0.9, 0.5, 0], "scale": [2.3, 2.3, 0.12], "color": "#2563EB"},
                {"id": "e1", "primitive": "sphere", "label": "Electron (e⁻)", "position": [1.5, 0.4, 0.2], "scale": [0.24, 0.24, 0.24], "color": "#06B6D4"},
            ],
        })

    # Biology: Cell / Plant / Reproduction / Photosynthesis
    if any(k in text for k in ("cell", "biology", "organelle", "nucleus", "plant", "reproduction", "photosynthesis")):
        return validate_scene_3d({
            "scene_type": "cell_biology",
            "title": "Eukaryotic Cell Structure",
            "caption": "Cell membrane, cytoplasm, central nucleus, and energy-producing mitochondria.",
            "camera_position": [0, 2.6, 5.4],
            "objects": [
                {"id": "membrane", "primitive": "sphere", "label": "Cell Membrane", "position": [0, 0, 0], "scale": [2.1, 1.5, 2.1], "color": "#22C55E", "opacity": 0.3},
                {"id": "nucleus", "primitive": "sphere", "label": "Nucleus (DNA)", "position": [0, 0.1, 0], "scale": [0.75, 0.75, 0.75], "color": "#7956E8", "highlighted": True},
                {"id": "mito1", "primitive": "cylinder", "label": "Mitochondria", "position": [1.0, -0.2, 0.6], "rotation": [0.4, 0.2, 1.1], "scale": [0.28, 0.65, 0.28], "color": "#F97316"},
                {"id": "vacuole", "primitive": "sphere", "label": "Vacuole", "position": [-0.9, 0.1, -0.5], "scale": [0.55, 0.45, 0.55], "color": "#38BDF8", "opacity": 0.7},
            ],
        })

    # Mathematics: Exponents / Cube / Geometry / Solids
    if any(k in text for k in ("exponent", "power", "cube", "square", "volume", "solid", "geometry", "mensuration")):
        return validate_scene_3d({
            "scene_type": "geometry",
            "title": "3D Cube Model (2³ = 2 × 2 × 2 = 8 unit cubes)",
            "caption": "A cube with side 2 units shows 3 dimensions: length × width × height.",
            "camera_position": [3.2, 2.6, 4.2],
            "objects": [
                {"id": "c1", "primitive": "box", "label": "2³ Unit Cube", "position": [-0.55, -0.55, -0.55], "scale": [0.9, 0.9, 0.9], "color": "#7956E8", "highlighted": True},
                {"id": "c2", "primitive": "box", "label": "", "position": [0.55, -0.55, -0.55], "scale": [0.9, 0.9, 0.9], "color": "#A48AF4"},
                {"id": "c3", "primitive": "box", "label": "", "position": [-0.55, 0.55, -0.55], "scale": [0.9, 0.9, 0.9], "color": "#A48AF4"},
                {"id": "c4", "primitive": "box", "label": "", "position": [0.55, 0.55, -0.55], "scale": [0.9, 0.9, 0.9], "color": "#38BDF8"},
                {"id": "c5", "primitive": "box", "label": "", "position": [-0.55, -0.55, 0.55], "scale": [0.9, 0.9, 0.9], "color": "#A48AF4"},
                {"id": "c6", "primitive": "box", "label": "", "position": [0.55, -0.55, 0.55], "scale": [0.9, 0.9, 0.9], "color": "#38BDF8"},
                {"id": "c7", "primitive": "box", "label": "", "position": [-0.55, 0.55, 0.55], "scale": [0.9, 0.9, 0.9], "color": "#38BDF8"},
                {"id": "c8", "primitive": "box", "label": "8th Unit", "position": [0.55, 0.55, 0.55], "scale": [0.9, 0.9, 0.9], "color": "#F59E0B", "highlighted": True},
            ],
        })

    # Physics: Force / Motion / Centripetal
    if any(k in text for k in ("force", "motion", "gravity", "physics", "velocity", "centripetal")):
        return validate_scene_3d({
            "scene_type": "physics_vector",
            "title": "Force & Motion Vector Model",
            "caption": "Object moving in a path with inward force vector toward the center.",
            "camera_position": [0, 3.0, 5.2],
            "objects": [
                {"id": "center", "primitive": "sphere", "label": "Center", "position": [0, 0, 0], "scale": [0.4, 0.4, 0.4], "color": "#28243A"},
                {"id": "orbit", "primitive": "torus", "label": "Path", "position": [0, 0, 0], "rotation": [1.57, 0, 0], "scale": [2.0, 2.0, 0.08], "color": "#A48AF4"},
                {"id": "mass", "primitive": "sphere", "label": "Mass (m)", "position": [2.0, 0, 0], "scale": [0.55, 0.55, 0.55], "color": "#2563EB", "highlighted": True},
                {"id": "force", "primitive": "arrow", "label": "Force (Fc)", "position": [1.0, 0, 0], "rotation": [0, 0, 1.57], "scale": [0.22, 1.4, 0.22], "color": "#EF4444", "highlighted": True},
            ],
        })

    # Geography: Earth Layers
    if any(k in text for k in ("earth", "crust", "mantle", "core", "geography", "landform")):
        return validate_scene_3d({
            "scene_type": "earth_layers",
            "title": "Earth's Interior Layers",
            "caption": "Inner core, outer core, mantle, and outer crust.",
            "camera_position": [2.5, 2.2, 4.8],
            "objects": [
                {"id": "core", "primitive": "sphere", "label": "Inner Core", "position": [0, 0, 0], "scale": [0.7, 0.7, 0.7], "color": "#F59E0B", "highlighted": True},
                {"id": "mantle", "primitive": "sphere", "label": "Mantle", "position": [0, 0, 0], "scale": [1.4, 1.4, 1.4], "color": "#EF4444", "opacity": 0.45},
                {"id": "crust", "primitive": "sphere", "label": "Crust", "position": [0, 0, 0], "scale": [2.0, 2.0, 2.0], "color": "#22C55E", "opacity": 0.28},
            ],
        })

    # Honest fallback: no decorative fake 3D object for abstract/text concepts
    return None
