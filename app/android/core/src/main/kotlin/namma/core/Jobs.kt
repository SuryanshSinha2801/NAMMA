package namma.core

import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.random.Random

object Pipeline {
    const val INBOX = "namma-inbox"                                    // private HF dataset <hf user>/namma-inbox
    const val GITHUB_REPO = "RazyAnas/NAMMA"
    const val BRANCH = "round3/finale"                                // 15 Dec: the final recipe lives here (was claude/wonderful-cori-i3fn41)
    const val PRESET = "final"                                        // v3/PIPELINE.json: run 7's recipe (switch room), sized for long takes
    const val TRIGGER_DIR = "colab/real_scenes/v3/inbox"
    const val WORKFLOW = "inbox.yml"
    val ACTIVE = setOf("uploaded", "training", "publishing")            // the pipeline still has work to do
    val FINAL = setOf("done", "failed")
    // Add a room (14 Dec): the new room's video goes to <hf user>/namma-rooms; a file in ROOM_DIR on ROOM_BRANCH starts room.yml,
    // a file in LINK_DIR starts the location server for the link check (ar-hloc.yml).
    const val ROOMS = "namma-rooms"
    const val ROOM_BRANCH = "round3/finale"
    const val ROOM_DIR = "colab/real_scenes/v3/rooms"
    const val LINK_DIR = "colab/real_scenes/v3/linkcheck"
}

/** A published tour, from its link: the Hugging Face Space and the tour's folder in it.
 *  https://<user>-<space>.static.hf.space/<folder>/index.html  or  https://huggingface.co/spaces/<user>/<space>/(resolve/main/)<folder>/... */
data class Tour(val space: String, val folder: String) {
    /** The tour's folder on the web, ending in '/'. */
    val base get() = "https://" + space.replace('/', '-').lowercase() + ".static.hf.space/" + folder + "/"

    companion object {
        private val FOLDER = Regex("^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")

        fun parse(link: String?): Tour? {
            val u = try { java.net.URI(link?.trim() ?: return null) } catch (e: Exception) { return null }
            val host = u.host?.lowercase() ?: return null
            val parts = (u.path ?: "").split('/').filter { it.isNotEmpty() }
            val t = when {
                host.endsWith(".static.hf.space") -> {
                    val sub = host.removeSuffix(".static.hf.space"); val i = sub.indexOf('-')   // our HF user names have no '-'
                    if (i <= 0 || i == sub.length - 1 || parts.isEmpty()) null else Tour(sub.substring(0, i) + "/" + sub.substring(i + 1), parts[0])
                }
                host == "huggingface.co" && parts.size >= 4 && parts[0] == "spaces" -> {
                    val rest = parts.drop(3).let { if (it.size >= 3 && it[0] == "resolve") it.drop(2) else it }
                    if (rest.isEmpty()) null else Tour(parts[1] + "/" + parts[2], rest[0])
                }
                else -> null
            }
            return t?.takeIf { FOLDER.matches(it.folder) && !it.folder.endsWith(".html") }
        }
    }
}

/** Stage of a job on the pipeline side (<job>/status.json, written by v3/inbox.py). */
class Status(val stage: String, val link: String?, val reason: String?, val updated: String?, val note: String?) {
    companion object {
        fun parse(text: String?): Status? {
            if (text.isNullOrBlank()) return null
            val j = JSONObject(text)
            fun s(k: String) = j.optString(k).takeIf { it.isNotEmpty() }
            return Status(j.optString("stage", "?"), s("link"), s("reason"), s("updated"), s("note"))
        }
    }
    val words get() = when (stage) {
        "uploaded" -> "Uploaded, waiting for the GPU"
        "training" -> "Building the 3D model (several hours)"
        "publishing" -> "Making the tour"
        "done" -> "Ready"
        "failed" -> "Failed: ${reason ?: "see the GitHub run"}"
        else -> stage
    }
}

object Jobs {
    fun newId(now: Long = System.currentTimeMillis(), rnd: Random = Random.Default): String =
        utc("yyyyMMdd-HHmmss").format(Date(now)) + "-" + "%04x".format(rnd.nextInt(0x10000))

    fun isoNow(now: Long = System.currentTimeMillis()): String = utc("yyyy-MM-dd'T'HH:mm:ss'Z'").format(Date(now))

    private fun utc(p: String) = SimpleDateFormat(p, Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }

    /** Push a trigger again? Only when a job still waits on the pipeline, no inbox workflow is queued or running, and the last
     *  push is at least minGap old (a job can wait hours for the GPU: one check every ~20 min is plenty). */
    fun needsKick(stages: Collection<String?>, activeRuns: Int, lastKickMs: Long, nowMs: Long, minGapMs: Long = 20 * 60_000L): Boolean =
        stages.any { it in Pipeline.ACTIVE } && activeRuns == 0 && nowMs - lastKickMs >= minGapMs
}
