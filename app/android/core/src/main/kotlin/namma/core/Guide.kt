package namma.core

/** What the app says, from docs/CAPTURE_GUIDE.md (SplatTour's method + what broke on our own videos). */
object Guide {
    /** Ticked before recording can start. */
    val checklist = listOf(
        "Clean the camera lens (a smudge makes every frame soft)",
        "Hold the phone sideways (landscape), slightly angled, and keep it steady",
        "Lights on, all of them, and keep them the same until the end; no sun moving in through windows",
        "Doors as you want them shown; nobody walks through while you film",
        "Plain walls: tape up a poster or put a chair or plant near them",
        "Start at the entrance. One video per floor, never cut it",
        "Ceiling fans off: a turning fan can never come out sharp",
        "Flight mode on (Wi-Fi too): a call must not stop the recording. Battery above 50 %, or a power bank plugged in",
    )

    const val LOCK = "Point at the brightest wall and tap LOCK: exposure, colour and focus stay fixed for the whole video"

    class Pass(val title: String, val say: String, val tip: String)

    /** The passes in every room (one take). */
    val passes = listOf(
        Pass("Lap 1: along the walls", "Lap one. Walk along the walls, about one metre away, looking straight ahead.",
            "About 1 m from the walls, phone at chest height, looking straight ahead"),
        Pass("Lap 2: the other way", "Lap two. The same lap the other way round, with the phone tilted a little down, so the floor is in the lower half.",
            "The other direction, phone tilted about 20° down: floor in the lower half, walls still in the upper half"),
        Pass("Lap 3: the ceiling", "Lap three. Walk the same lap with the phone tilted a little up, so the ceiling is in the upper half.",
            "Tilted about 20° up: ceiling in the upper half, walls in the lower half. What is never filmed stays a hole"),
        Pass("Loops around furniture", "Now walk a loop around the bed, the table and other big things, so each is seen from all sides.",
            "Walk around each big piece (spiral), don't stand and turn"),
        Pass("Corner to corner", "Now cross the room corner to corner, both diagonals.",
            "Cross along both diagonals, slowly"),
        Pass("Next room or stop", "Walk through the doorway slowly, a little past where the tour should end. Tap next room, or stop if this was the last one.",
            "Doorways: slowly through the middle, once in and once out; go a bit beyond the edge"),
    )

    /** Add a room to a finished model (docs/CAPTURE_GUIDE.md, "Add a room"; measured 13-14 Dec: the family room onto the kitchen). */
    val roomChecklist = listOf(
        "Same phone, same lens and the same lights as the first video",
        "Stand INSIDE the part that is already built, 3-5 m before the doorway to the new room",
        "The doorway and something unique (a sign, a switch board) are in view at the start",
        "One new video for this room only; you will walk back out through the same doorway at the end",
        "Nobody walks through while you film",
    )

    /** The passes when adding a room: start in the built part, the usual laps in the new room, back out the same doorway. */
    val roomPasses = listOf(
        Pass("Start in the built part", "Film the built part for ten seconds, with the doorway in view. Then walk slowly through the doorway.",
            "5-10 s in the part already built, doorway and something unique in view; then slowly through the middle of the doorway"),
    ) + passes.dropLast(1) + listOf(
        Pass("Back out the same doorway", "Walk back out through the same doorway into the built part, and film it for a few seconds. Then tap stop.",
            "Slowly back through the same doorway; 3-5 s in the built part; then STOP"),
    )

    /** Always on screen while recording. */
    val rules = listOf(
        "Walk, don't pan: zoom with your feet",
        "Turn slowly: 4 seconds for a quarter turn",
        "Never point straight at the floor or the ceiling: walls stay in the picture",
        "Move smoothly; sharp frames beat more frames",
        "Mirrors: pass them sideways",
    )
}
