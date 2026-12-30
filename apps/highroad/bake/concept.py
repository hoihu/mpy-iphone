"""The car model both car scripts start from (CarConcept.glb): what its parts are made of,
which ones are left out, how many triangles each may keep, and where the game puts it."""
import numpy as np

# materials of the game: 0 paint, 1 black trim, 2 glass, 3 tyre, 4 rim, 5 headlight, 6 tail light, 7 signal,
# 8 dark inside, 9 second paint (carbon), 10 brake disc
RULE = [("Paint 1", 0), ("Paint 2", 9), ("Glass", 2), ("Tire", 3), ("Rim", 4), ("Headlight", 5), ("Brakelight", 6),
        ("Signal", 7), ("Mirror", 2), ("Disc", 10), ("Brake", 10), ("Interior", 8), ("Dash", 8), ("Floormat", 8),
        ("Panel", 1), ("Mechanical", 1), ("Hardware", 1), ("License", 1)]
SKIP = ("Interior", "Pedal", "Engine", "Wiper", "HoodInterior", "Axles", "Floor", "BrakePad", "Seat")


def kind(name):
    for k, v in RULE:
        if k in name:
            return v
    return 1


KEEP = ("InteriorMid", "InteriorRearPanels", "InteriorRearHatch", "InteriorDoorL01", "InteriorDoorR01")
# triangles left of each part (the back of the car is what the player looks at)
BUDGET = {"BodyHoodTopgrill": 160, "BodyHoodUnder": 90, "BodyWindshieldGasket": 160, "WindowGasket": 90, "BodyRearPanelsColor1": 1900, "BodyPanelsColor2": 1300, "BodyHood": 900, "BodyPillars": 800,
          "BodyDoorLColor1": 460, "BodyDoorRColor1": 460, "BodyDoorLColor2": 260, "BodyDoorRColor2": 260,
          "BodyTaillightsPanels": 420, "BodyRearwindow": 420, "BodyWindshield": 320, "BodyRoofPanel": 220,
          "BodyWindowsRearSides": 160, "InteriorMid": 260, "InteriorRearPanels": 420,
          "InteriorRearHatch": 220, "BodyUnderside": 420, "Mirror": 90, "Rim": 420, "Mesh_9": 300, "Disc": 60}
AXLE = -0.0875       # y half way between the axles, the car facing -y


def place(p):
    """From Blender's car (nose to -y) to the game's (nose to +y)."""
    return np.array([-p[0], -(p[1] - AXLE), p[2]])
