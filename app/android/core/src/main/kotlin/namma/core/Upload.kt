package namma.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.io.RandomAccessFile

/** A recording's upload to the inbox, resumable at any point: the video is cut into parts (each its own LFS object, hashed
 *  once), every finished part is written to the state file at once, and a resumed upload asks the Hub which parts it already
 *  has. At the end one commit adds <job>/parts/000.., <job>/video.json (how to join them), meta.json and status.json
 *  ('uploaded'); the pipeline joins the parts again (v3/inbox.py assemble).
 *  15 Dec: a long take is saved as several short video files (CameraRig). They are sent one after the other; video.json then
 *  lists them under "videos" (each with its own size, sha256 and parts) and the pipeline joins them into one video, in order. */
class Upload(val videos: List<File>, val state: File, val job: String, private val partSize: Long = 32L shl 20) {
    constructor(video: File, state: File, job: String, partSize: Long = 32L shl 20) : this(listOf(video), state, job, partSize)

    class Part(val index: Int, val file: Int, val offset: Long, val length: Long, val sha256: String, var done: Boolean) {
        val path get() = "%03d".format(index)
    }

    var parts: List<Part> = emptyList(); private set
    var sha256 = ""; private set                                       // of the only file, or of the first of several
    private var shas: List<String> = emptyList()
    var committed = false; private set
    val total get() = videos.sumOf { it.length() }
    val sent get() = parts.filter { it.done }.sumOf { it.length }

    /** Load the saved state, or cut and hash the video (seconds for a few hundred MB). */
    fun prepare() {
        if (state.exists()) {
            val s = JSONObject(state.readText())
            if (s.getLong("size") == total && s.optInt("files", 1) == videos.size && s.getString("job") == job) {
                sha256 = s.getString("sha256"); committed = s.optBoolean("committed")
                shas = s.optJSONArray("shas")?.let { h -> (0 until h.length()).map { h.getString(it) } } ?: listOf(sha256)
                val a = s.getJSONArray("parts")
                parts = (0 until a.length()).map { a.getJSONObject(it).let { p -> Part(p.getInt("i"), p.optInt("f", 0), p.getLong("o"), p.getLong("n"), p.getString("h"), p.getBoolean("d")) } }
                return
            }
        }
        val out = ArrayList<Part>(); val buf = ByteArray(1 shl 20); val hs = ArrayList<String>(); var i = 0
        for ((fi, video) in videos.withIndex()) RandomAccessFile(video, "r").use { raf ->
            val whole = MessageDigest.getInstance("SHA-256"); var o = 0L
            while (o < video.length()) {
                val n = minOf(partSize, video.length() - o); val md = MessageDigest.getInstance("SHA-256"); var left = n
                while (left > 0) { val k = raf.read(buf, 0, minOf(buf.size.toLong(), left).toInt()); if (k < 0) error("video shorter than expected"); md.update(buf, 0, k); whole.update(buf, 0, k); left -= k }
                out.add(Part(i++, fi, o, n, hex(md.digest()), false)); o += n
            }
            hs.add(hex(whole.digest()))
        }
        parts = out; shas = hs; sha256 = hs.first(); save()
    }

    fun save() {
        val a = JSONArray(); parts.forEach { a.put(JSONObject().put("i", it.index).put("f", it.file).put("o", it.offset).put("n", it.length).put("h", it.sha256).put("d", it.done)) }
        val tmp = File(state.path + ".tmp")
        tmp.writeText(JSONObject().put("job", job).put("size", total).put("files", videos.size).put("shas", JSONArray(shas)).put("sha256", sha256).put("committed", committed).put("parts", a).toString())
        tmp.renameTo(state)
    }

    /** Send what is missing, then commit. stop(): checked between parts (return true to pause; run() again resumes).
     *  progress(sent, total) in bytes. Returns true once committed. */
    fun run(hub: Hub, repo: String, meta: JSONObject, stop: () -> Boolean = { false }, progress: (Long, Long) -> Unit = { _, _ -> }): Boolean {
        if (committed) return true
        if (parts.isEmpty()) prepare()
        for (p in parts) {
            if (p.done) continue
            if (stop()) return false
            val base = sent
            hub.putObject(repo, videos[p.file], p.offset, p.length, p.sha256) { progress(base + it, total) }
            p.done = true; save(); progress(sent, total)
        }
        if (stop()) return false
        if (hub.readText(repo, "$job/status.json") != null) { committed = true; save(); return true }   // committed before the app died
        val now = Jobs.isoNow()
        fun one(i: Int) = JSONObject().put("name", videos[i].name).put("size", videos[i].length()).put("sha256", shas[i])
            .put("parts", JSONArray(parts.filter { it.file == i }.map { "$job/parts/${it.path}" }))
        val manifest = if (videos.size == 1) one(0) else JSONObject().put("name", "video.mp4").put("size", total).put("videos", JSONArray(videos.indices.map { one(it) }))
        val status = JSONObject().put("stage", "uploaded").put("updated", now).put("history", JSONArray().put(JSONArray(listOf(now, "uploaded"))))
        hub.commit(repo, "$job: uploaded", parts.map { Hub.LfsFile("$job/parts/${it.path}", it.sha256, it.length) },
            linkedMapOf("$job/video.json" to manifest.toString(1).toByteArray(), "$job/meta.json" to meta.toString(1).toByteArray(),
                "$job/status.json" to status.toString(1).toByteArray()))
        committed = true; save(); return true
    }

    private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
}
