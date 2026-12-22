#!/usr/bin/env python3
"""Formulas shared by the particle tools. Standard library only, SI units (m, s, kg).

Importable module. Run with --help for a quick table of common values.
"""
from __future__ import annotations

import argparse
import math

G = 9.81                 # m/s^2
AIR_DENSITY = 1.225      # kg/m^3, sea level
AIR_VISCOSITY = 1.81e-5  # Pa s, about 15-20 degrees C
CD_FLAT_PLATE = 1.28     # NASA Glenn, plate face-on


def terminal_speed(mass_per_area: float, cd: float = CD_FLAT_PLATE, rho: float = AIR_DENSITY) -> float:
    """Quadratic-drag terminal speed of a flake falling face-on. mass_per_area in kg/m^2 (80 gsm = 0.08)."""
    return math.sqrt(2.0 * mass_per_area * G / (rho * cd))


def stokes_settling_speed(diameter: float, particle_density: float = 1000.0,
                          rho: float = AIR_DENSITY, viscosity: float = AIR_VISCOSITY) -> float:
    """Stokes settling speed of a small sphere. Valid while particle Reynolds number < 1."""
    radius = diameter / 2.0
    return 2.0 / 9.0 * (particle_density - rho) * G * radius * radius / viscosity


def reynolds(speed: float, diameter: float, rho: float = AIR_DENSITY, viscosity: float = AIR_VISCOSITY) -> float:
    return rho * speed * diameter / viscosity


def response_time(terminal: float, g: float = G) -> float:
    """Time constant tau of linear drag that gives this terminal speed: v_t = g * tau."""
    return terminal / g


def exposure_time(fps: float, shutter_angle: float = 180.0) -> float:
    """Seconds the shutter is open: (angle / 360) / fps."""
    return shutter_angle / 360.0 / fps


def streak_length(speed: float, fps: float, shutter_angle: float = 180.0) -> float:
    """World-space length a particle smears across during one exposure."""
    return speed * exposure_time(fps, shutter_angle)


def focal_pixels(height_px: float, vfov_deg: float) -> float:
    """Pinhole focal length in pixels from the vertical field of view."""
    return height_px / (2.0 * math.tan(math.radians(vfov_deg) / 2.0))


def projected_pixels(size: float, depth: float, height_px: float, vfov_deg: float) -> float:
    return size * focal_pixels(height_px, vfov_deg) / depth


def coc_pixels(aperture_diameter: float, focus: float, depth: float, height_px: float, vfov_deg: float) -> float:
    """Thin-lens blur circle diameter in pixels: A * f_px * |1/focus - 1/depth|."""
    return aperture_diameter * focal_pixels(height_px, vfov_deg) * abs(1.0 / focus - 1.0 / depth)


def ramp(r: float) -> float:
    """Bridson's smooth ramp for curl noise near boundaries (equation 4 of the 2007 paper)."""
    if r >= 1.0:
        return 1.0
    if r <= -1.0:
        return -1.0
    return r * (15.0 - 10.0 * r * r + 3.0 * r ** 4) / 8.0


def blender_drag_size(terminal: float, drag_factor: float = 0.5, mass: float = 1.0, g: float = G) -> float:
    """particle_size that gives a terminal speed in Blender's Newtonian particle system.

    Measured in Blender 5.3.1: acceleration = g - drag_factor * size^2 * v^2 / mass, so
    size = sqrt(mass * g / drag_factor) / v_t. With mass = 1, force fields act as accelerations.
    particle_size also scales instanced objects, so model the instance at (wanted size / size).
    """
    return math.sqrt(mass * g / drag_factor) / terminal


def blender_restitution_damping(restitution: float) -> float:
    """Collision modifier damping_factor for a coefficient of restitution (measured: e = 1 - damping)."""
    return min(1.0, max(0.0, 1.0 - restitution))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Print common particle settling speeds.")
    p.add_argument("--gsm", type=float, default=80.0, help="paper weight for the confetti row (g/m^2)")
    a = p.parse_args(argv)
    for um in (1, 10, 30, 100):
        v = stokes_settling_speed(um * 1e-6)
        print(f"sphere {um:>4} um, 1000 kg/m^3: {v * 1000:9.3f} mm/s  (Re {reynolds(v, um * 1e-6):.3g})")
    print(f"flake {a.gsm:g} g/m^2 face-on: {terminal_speed(a.gsm / 1000):.2f} m/s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
