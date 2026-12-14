package namma.capture

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import namma.core.Tour

/** Add a room to a building that already has a 3D tour (14 Dec). Which tour (one of this phone's finished recordings, or a pasted
 *  link) -> how to film it (docs/CAPTURE_GUIDE.md, "Add a room") -> an optional link check (the phone's camera is placed in the
 *  building's map, so the new video will join) -> the guided recording. The video then goes to room.yml, which places the new
 *  frames into the building's camera map, trains only the new room and publishes a NEW copy of the tour with both. */
class AddRoomActivity : Activity() {
    private lateinit var body: LinearLayout
    private var link: String? = null; private var name = "this building"

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        link = intent.getStringExtra(EXTRA_TOUR) ?: Store.prefs(this).getString("lastRoomTour", null)
        name = intent.getStringExtra(EXTRA_NAME) ?: Store.prefs(this).getString("lastRoomName", null) ?: name
        val root = Ui.column(this).apply { setBackgroundColor(Ui.BG) }
        root.addView(Ui.text(this, "Add a room", 26f, bold = true))
        root.addView(Ui.text(this, "Film one more room of a building that already has its 3D tour. Only the new room is built; " +
            "the rest of the building, its places and routes stay as they are. You get a new tour link with both.", 14f, Ui.DIM))
        body = Ui.column(this, 0); root.addView(body)
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.BG); addView(root); Ui.insets(this, root) })
        render()
    }

    private fun render() {
        body.removeAllViews()
        val tour = Tour.parse(link)
        body.addView(Ui.wide(Ui.text(this, "1. Which building", 18f, bold = true), this, 18))
        if (tour != null) {
            body.addView(Ui.text(this, "$name\n${tour.space} · ${tour.folder.take(24)}…", 14f, Ui.ACCENT))
            body.addView(Ui.wide(Ui.button(this, "Choose another building", Ui.CARD) { link = null; render() }, this))
        } else {
            val done = Store.all(this).filter { it.link != null && it.stage == "done" }.sortedByDescending { it.created }
            if (done.isEmpty()) body.addView(Ui.text(this, "No finished tour on this phone yet: paste the tour link below.", 14f, Ui.DIM))
            for (j in done) body.addView(Ui.wide(Ui.button(this, (if (j.room) "＋ " else "") + j.name, Ui.CARD) { use(j.link, j.name) }, this))
            val paste = EditText(this).apply { hint = "or paste the tour link (https://…static.hf.space/…/index.html)"; setTextColor(Ui.TEXT); setHintTextColor(Ui.DIM); textSize = 14f }
            body.addView(Ui.wide(paste, this, 12))
            body.addView(Ui.wide(Ui.button(this, "Use this link", Ui.ACCENT) {
                if (Tour.parse(paste.text.toString()) == null) toast("That is not a tour link") else use(paste.text.toString().trim(), "the pasted tour")
            }, this))
            return
        }

        body.addView(Ui.wide(Ui.text(this, "2. How to film the new room", 18f, bold = true), this, 22))
        val steps = listOf(
            "Same phone, same lens, same video settings and the same lights as the first video. The app locks exposure, colour and focus as before.",
            "Start INSIDE the part that is already built, 3-5 m before the doorway to the new room. Film 5-10 s there with the doorway and something unique in view (a sign, a switch board). This is what places the new video.",
            "Walk slowly through the middle of the doorway into the new room, then film it with the usual laps: along the walls, the other way, around big furniture, corner to corner.",
            "End by walking back out through the same doorway into the built part, 3-5 s.",
            "One video per room. For a new floor, start on the landing or the stair of the built floor.",
        )
        steps.forEachIndexed { i, s -> body.addView(Ui.text(this, "${i + 1}.  $s", 15f)) }

        body.addView(Ui.wide(Ui.text(this, "3. Check the link (optional, before filming)", 18f, bold = true), this, 22))
        body.addView(Ui.text(this, "Stand where the new video will start and point the phone the same way. The check places the camera in the " +
            "building's map: when it says \"Linked to the building\", the new video will join. The location server needs about 5 minutes to " +
            "start the first time.", 14f, Ui.DIM))
        val note = Ui.text(this, "", 13f, Ui.DIM)
        body.addView(Ui.wide(Ui.button(this, "Check the link", Ui.CARD) {
            note.text = "Starting the location server…"
            Thread {
                val err = try { Work.linkCheck(this, tour); null } catch (e: Exception) { e.message }
                runOnUiThread {
                    note.text = if (err == null) "Location server asked for (about 5 min). The check page opens now; tap Reload there until it says Ready."
                                else "Could not ask for the location server: $err. You can still film."
                    if (err == null) startActivity(Intent(this, LinkActivity::class.java).putExtra(LinkActivity.EXTRA_URL, tour.base + "link.html"))
                }
            }.start()
        }, this))
        body.addView(Ui.wide(Ui.button(this, "Open the check page again", Ui.CARD) {
            startActivity(Intent(this, LinkActivity::class.java).putExtra(LinkActivity.EXTRA_URL, tour.base + "link.html"))
        }, this, 6))
        body.addView(note)

        body.addView(Ui.wide(Ui.text(this, "4. Record", 18f, bold = true), this, 22))
        body.addView(Ui.wide(Ui.button(this, "●  Record the new room", Ui.WARN) {
            startActivity(Intent(this, RecordActivity::class.java).putExtra(RecordActivity.EXTRA_ROOM_OF, link).putExtra(RecordActivity.EXTRA_ROOM_NAME, name))
            finish()
        }, this))
        body.addView(Ui.text(this, "After you stop, the app checks the video and uploads it. The new tour link appears in Your recordings " +
            "(about 1-2 hours, longer if the GPU queue is full).", 13f, Ui.DIM))
    }

    private fun use(l: String?, n: String) {
        link = l; name = n
        Store.prefs(this).edit().putString("lastRoomTour", l).putString("lastRoomName", n).apply()
        render()
    }

    private fun toast(s: String) = android.widget.Toast.makeText(this, s, android.widget.Toast.LENGTH_SHORT).show()

    companion object { const val EXTRA_TOUR = "tour"; const val EXTRA_NAME = "name" }
}
