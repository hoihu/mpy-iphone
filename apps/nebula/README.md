# Nebula Strike

Nebula Strike tells a story over four sectors of five waves each: the
flagship Aurora went silent, and command and a rescued pilot talk you
through the swarm that took her (a radio panel under the score). Every
ship, saucer, asteroid and boss is a low-poly 3D model drawn by
`fbdev`'s mesh renderer (`art.py`); each sector's nebula, stars
and planets (an earth with clouds and city lights, a ringed giant, a
lava world, an ice giant, their moons) are computed on the phone in
`@micropython.viper` (`sky.py`, `vfx.py`), the next sector's
during the boss fight. Escape pods drift through some waves: every
fourth one picked up is an extra life, and all of them count at the
end. Carriers launch saucers until sunk; a warp jump has a trail of
sparks to fly through; the fourth boss is the Aurora herself.

Its music drives, and turns darker while a boss is on the screen without
losing the beat. The effects: guns, hits and explosions by size, a radio's
chirps, a beam that whines as it gathers, the serpent's breath, the pods'
beacons (`sound.py`).
