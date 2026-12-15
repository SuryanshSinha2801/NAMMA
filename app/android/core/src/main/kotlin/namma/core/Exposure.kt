package namma.core

import kotlin.math.max

/** The shutter that does not flicker. Room lights pulse 100 times a second on 50 Hz mains (India); a shutter shorter than one
 *  pulse catches a different brightness on every line of the picture: dark bands that crawl through the video (owner, 15 Dec: "dark
 *  patches are moving" at 1/500 s). So the shutter is one whole pulse, 1/100 s (1/120 s on 60 Hz mains), and the ISO does the
 *  rest. Daylight too bright for that at the lowest ISO: shorter. Too dark at ISO 6400: two pulses (1/50 s) and "more lights". */
object Exposure {
    const val ISO_CAP = 6400                 // above this the picture is mostly noise on a phone

    class Pick(val ns: Long, val iso: Int, val warn: String?) {
        val words get() = "1/${Math.round(1e9 / ns)} s, ISO $iso"
    }

    /** One pulse of the room lights, in ns. */
    fun pulse(mainsHz: Int) = 1_000_000_000L / (2 * mainsHz)

    /** autoNs / autoIso: what auto exposure chose on the brightest wall; ranges: the sensor's. */
    fun pick(autoNs: Long, autoIso: Int, isoMin: Int, isoMax: Int, nsMin: Long, nsMax: Long, mainsHz: Int = 50): Pick {
        val ev = autoNs.toDouble() * autoIso                                         // brightness = time x gain
        val top = minOf(isoMax, ISO_CAP); val p = pulse(mainsHz)
        val t = when {
            ev / p < isoMin -> max(nsMin, (ev / isoMin).toLong())
            ev / p > top -> 2 * p
            else -> p
        }.coerceIn(nsMin, nsMax)
        val need = ev / t
        val warn = if (ev / p > top) "Too dark for a sharp picture: switch more lights on" else null
        return Pick(t, Math.round(need).toInt().coerceIn(isoMin, isoMax), warn)
    }
}
