"""Validated 3D scene generator & intelligent teaching medium selector."""

from typing import Optional
from mimo_curriculum.whiteboard_schema import validate_scene_3d

_3D_KEYWORDS = (
    "heart", "circulation", "blood flow", "digest", "stomach", "intestine",
    "solar system", "planet", "orbit", "sun", "water", "h2o", "co2",
    "molecule", "atom", "electron", "proton", "bohr", "plant cell", "cell",
    "organelle", "nucleus", "photosynthesis", "exponent", "power", "cube",
    "volume", "solid", "geometry", "mensuration", "force", "motion",
    "gravity", "centripetal", "earth", "crust", "mantle", "core",
)


def select_teaching_medium(
    subject: str,
    chapter: str,
    topic: str = "",
    explanation: str = "",
) -> dict:
    """Intelligently choose the best teaching medium for the concept."""
    text = f"{subject} {chapter} {topic} {explanation}".lower()
    subj = (subject or "").lower()

    if any(k in text for k in ("heart", "solar system", "orbit", "digest", "centripetal", "blood flow")):
        return {
            "medium": "3d_animation",
            "needs_3d": True,
            "duration_sec": 18,
            "reason": "Spatial motion and multi-part anatomy/orbits benefit from a short animated 3D segment.",
        }
    if any(k in text for k in _3D_KEYWORDS):
        return {
            "medium": "3d_model",
            "needs_3d": True,
            "duration_sec": 14,
            "reason": "3D spatial structure helps visualize geometry, molecules, cells, or layers.",
        }
    if any(k in text for k in ("history", "timeline", "dynasty", "revolution", "war", "freedom", "empire")) or "hist" in subj:
        return {
            "medium": "timeline_map",
            "needs_3d": False,
            "duration_sec": 12,
            "reason": "Chronological events are clearest on a structured timeline.",
        }
    if any(k in text for k in ("graph", "chart", "percentage", "ratio", "data", "statistics", "budget")) or "econ" in subj:
        return {
            "medium": "chart_graph",
            "needs_3d": False,
            "duration_sec": 12,
            "reason": "Quantitative comparisons are clearest as a chart or table.",
        }
    if any(k in text for k in ("equation", "algebra", "linear", "fraction", "solve", "formula")) or "math" in subj:
        return {
            "medium": "whiteboard_steps",
            "needs_3d": False,
            "duration_sec": 12,
            "reason": "Step-by-step whiteboard derivations teach problem solving without distracting 3D.",
        }
    if any(k in text for k in ("cycle", "process", "stage", "food chain", "ecosystem", "circuit")):
        return {
            "medium": "2d_diagram",
            "needs_3d": False,
            "duration_sec": 10,
            "reason": "Process flows are clearest as a labelled 2D diagram.",
        }
    return {
        "medium": "text_example",
        "needs_3d": False,
        "duration_sec": 8,
        "reason": "Clear explanation and everyday examples are sufficient without heavy visuals.",
    }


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

    # Biology: Human Heart (4 chambers + blood flow)
    if any(k in text for k in ("heart", "circulation", "blood flow")):
        return validate_scene_3d({
            "scene_type": "heart",
            "title": "Human Heart — 4 Chambers & Blood Flow",
            "caption": "Deoxygenated blood enters the right side; oxygenated blood is pumped from the left side.",
            "camera_position": [0, 1.8, 5.4],
            "segment_duration_sec": 18,
            "animate": "pulse",
            "highlight_sequence": [
                {"object_id": "ra", "label": "Right Atrium", "caption": "Receives deoxygenated blood from the body."},
                {"object_id": "rv", "label": "Right Ventricle", "caption": "Pumps deoxygenated blood to the lungs."},
                {"object_id": "la", "label": "Left Atrium", "caption": "Receives oxygen-rich blood from the lungs."},
                {"object_id": "lv", "label": "Left Ventricle", "caption": "Pumps oxygen-rich blood to the whole body."},
            ],
            "objects": [
                {"id": "ra", "primitive": "sphere", "label": "Right Atrium", "position": [-0.9, 0.75, 0], "scale": [0.75, 0.75, 0.75], "color": "#3B82F6", "highlighted": True},
                {"id": "rv", "primitive": "sphere", "label": "Right Ventricle", "position": [-0.75, -0.65, 0], "scale": [0.85, 0.95, 0.8], "color": "#2563EB"},
                {"id": "la", "primitive": "sphere", "label": "Left Atrium", "position": [0.9, 0.75, 0], "scale": [0.75, 0.75, 0.75], "color": "#F87171"},
                {"id": "lv", "primitive": "sphere", "label": "Left Ventricle", "position": [0.75, -0.65, 0], "scale": [0.92, 1.05, 0.88], "color": "#EF4444", "highlighted": True},
                {"id": "flow_r", "primitive": "arrow", "label": "To Lungs", "position": [-0.85, 0.05, 0.75], "rotation": [0, 0, 3.14], "scale": [0.16, 0.85, 0.16], "color": "#60A5FA"},
                {"id": "flow_l", "primitive": "arrow", "label": "To Body", "position": [0.85, 0.05, 0.75], "rotation": [0, 0, 0], "scale": [0.16, 0.85, 0.16], "color": "#FCA5A5"},
            ],
        })

    # Biology: Digestive System
    if any(k in text for k in ("digest", "stomach", "intestine", "nutrition in animals")):
        return validate_scene_3d({
            "scene_type": "digestive_system",
            "title": "Human Digestive System Path",
            "caption": "Food travels from Esophagus → Stomach → Small Intestine → Large Intestine.",
            "camera_position": [0, 1.6, 5.8],
            "segment_duration_sec": 16,
            "animate": "flow",
            "highlight_sequence": [
                {"object_id": "eso", "label": "Esophagus", "caption": "Carries food downward by peristalsis."},
                {"object_id": "stom", "label": "Stomach", "caption": "Churns food with acid and digestive enzymes."},
                {"object_id": "small_i", "label": "Small Intestine", "caption": "Absorbs nutrients into the bloodstream."},
                {"object_id": "large_i", "label": "Large Intestine", "caption": "Absorbs water and minerals."},
            ],
            "objects": [
                {"id": "eso", "primitive": "cylinder", "label": "Esophagus", "position": [0, 1.45, 0], "scale": [0.28, 1.1, 0.28], "color": "#F472B6"},
                {"id": "stom", "primitive": "sphere", "label": "Stomach", "position": [0.35, 0.45, 0], "scale": [0.9, 0.65, 0.6], "color": "#FB923C", "highlighted": True},
                {"id": "small_i", "primitive": "torus", "label": "Small Intestine", "position": [0, -0.65, 0], "scale": [0.9, 0.75, 0.35], "color": "#FBBF24"},
                {"id": "large_i", "primitive": "torus", "label": "Large Intestine", "position": [0, -0.65, -0.2], "scale": [1.35, 1.15, 0.3], "color": "#10B981"},
            ],
        })

    # Astronomy / Geography: Solar System
    if any(k in text for k in ("solar system", "planet", "orbit", "galaxy")):
        return validate_scene_3d({
            "scene_type": "solar_system",
            "title": "Solar System — Planetary Orbits",
            "caption": "Planets revolve around the Sun along elliptical orbits.",
            "camera_position": [0, 4.2, 6.2],
            "segment_duration_sec": 18,
            "animate": "orbit",
            "highlight_sequence": [
                {"object_id": "sun", "label": "Sun", "caption": "Central star providing light and gravitational pull."},
                {"object_id": "earth", "label": "Earth", "caption": "Third planet from the Sun, supporting life."},
                {"object_id": "mars", "label": "Mars", "caption": "The Red Planet, fourth from the Sun."},
            ],
            "objects": [
                {"id": "sun", "primitive": "sphere", "label": "Sun", "position": [0, 0, 0], "scale": [0.95, 0.95, 0.95], "color": "#F59E0B", "highlighted": True},
                {"id": "orbit1", "primitive": "ring", "label": "", "position": [0, 0, 0], "rotation": [1.57, 0, 0], "scale": [1.7, 1.7, 1], "color": "#94A3B8"},
                {"id": "earth", "primitive": "sphere", "label": "Earth", "position": [1.7, 0, 0], "scale": [0.36, 0.36, 0.36], "color": "#3B82F6"},
                {"id": "orbit2", "primitive": "ring", "label": "", "position": [0, 0, 0], "rotation": [1.57, 0, 0], "scale": [2.6, 2.6, 1], "color": "#CBD5E1"},
                {"id": "mars", "primitive": "sphere", "label": "Mars", "position": [-2.6, 0, 0], "scale": [0.3, 0.3, 0.3], "color": "#EF4444"},
            ],
        })

    # Chemistry: Water / Air & Water / Molecules / Atoms
    if any(k in text for k in ("water", "h2o", "air and water", "molecule", "chemical")):
        if "co2" in text or "carbon dioxide" in text:
            return validate_scene_3d({
                "scene_type": "molecule",
                "title": "Carbon Dioxide (CO₂) Molecule",
                "caption": "Linear molecule: 1 Carbon atom bonded to 2 Oxygen atoms.",
                "camera_position": [0, 1.8, 5.2],
                "segment_duration_sec": 12,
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
            "segment_duration_sec": 12,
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
            "segment_duration_sec": 14,
            "animate": "orbit",
            "objects": [
                {"id": "nuc", "primitive": "sphere", "label": "Nucleus (p⁺ + n⁰)", "position": [0, 0, 0], "scale": [0.7, 0.7, 0.7], "color": "#EF4444", "highlighted": True},
                {"id": "shell1", "primitive": "torus", "label": "K-Shell", "position": [0, 0, 0], "rotation": [1.1, 0.3, 0], "scale": [1.6, 1.6, 0.12], "color": "#7956E8"},
                {"id": "shell2", "primitive": "torus", "label": "L-Shell", "position": [0, 0, 0], "rotation": [-0.9, 0.5, 0], "scale": [2.3, 2.3, 0.12], "color": "#2563EB"},
                {"id": "e1", "primitive": "sphere", "label": "Electron (e⁻)", "position": [1.5, 0.4, 0.2], "scale": [0.24, 0.24, 0.24], "color": "#06B6D4"},
            ],
        })

    # Biology: Plant Cell vs Animal/Eukaryotic Cell
    if "plant cell" in text or ("plant" in text and "cell" in text):
        return validate_scene_3d({
            "scene_type": "plant_cell",
            "title": "Plant Cell — Internal Structures",
            "caption": "Rigid cell wall, large central vacuole, green chloroplasts, and nucleus.",
            "camera_position": [0, 2.6, 5.4],
            "segment_duration_sec": 15,
            "highlight_sequence": [
                {"object_id": "wall", "label": "Cell Wall", "caption": "Outer rigid cellulose layer giving shape."},
                {"object_id": "vacuole", "label": "Central Vacuole", "caption": "Stores water and maintains turgor pressure."},
                {"object_id": "chloro", "label": "Chloroplast", "caption": "Captures sunlight for photosynthesis."},
                {"object_id": "nucleus", "label": "Nucleus", "caption": "Controls cell activities and holds DNA."},
            ],
            "objects": [
                {"id": "wall", "primitive": "box", "label": "Cell Wall", "position": [0, 0, 0], "scale": [3.4, 2.2, 2.6], "color": "#16A34A", "opacity": 0.25},
                {"id": "vacuole", "primitive": "sphere", "label": "Central Vacuole", "position": [-0.45, 0, 0], "scale": [1.2, 0.85, 0.9], "color": "#38BDF8", "opacity": 0.75},
                {"id": "nucleus", "primitive": "sphere", "label": "Nucleus", "position": [0.95, 0.3, 0.2], "scale": [0.6, 0.6, 0.6], "color": "#7956E8", "highlighted": True},
                {"id": "chloro", "primitive": "cylinder", "label": "Chloroplast", "position": [0.85, -0.55, 0.5], "rotation": [0.3, 0.2, 1.2], "scale": [0.26, 0.6, 0.26], "color": "#22C55E"},
            ],
        })

    if any(k in text for k in ("cell", "biology", "organelle", "nucleus", "plant", "reproduction", "photosynthesis")):
        return validate_scene_3d({
            "scene_type": "cell_biology",
            "title": "Eukaryotic Cell Structure",
            "caption": "Cell membrane, cytoplasm, central nucleus, and energy-producing mitochondria.",
            "camera_position": [0, 2.6, 5.4],
            "segment_duration_sec": 14,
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
            "segment_duration_sec": 12,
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
            "segment_duration_sec": 14,
            "animate": "orbit",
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
            "segment_duration_sec": 14,
            "objects": [
                {"id": "core", "primitive": "sphere", "label": "Inner Core", "position": [0, 0, 0], "scale": [0.7, 0.7, 0.7], "color": "#F59E0B", "highlighted": True},
                {"id": "mantle", "primitive": "sphere", "label": "Mantle", "position": [0, 0, 0], "scale": [1.4, 1.4, 1.4], "color": "#EF4444", "opacity": 0.45},
                {"id": "crust", "primitive": "sphere", "label": "Crust", "position": [0, 0, 0], "scale": [2.0, 2.0, 2.0], "color": "#22C55E", "opacity": 0.28},
            ],
        })

    # Honest fallback: no decorative fake 3D object for abstract/text concepts
    return None
