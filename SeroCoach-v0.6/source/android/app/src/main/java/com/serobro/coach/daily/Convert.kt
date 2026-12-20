package com.serobro.coach.daily

import java.time.ZoneId
import java.time.ZonedDateTime
import java.util.Locale

/**
 * `convert` tool (shared/README.md): units (length, mass, volume incl. cooking, area, speed, time, data, energy, pressure,
 * power), temperature, fuel economy, currency (rates supplied by the caller: open.er-api.com -> frankfurter.app, cached
 * 1 h) and time zones. Same tables as sim/daily.py. Pure Kotlin, unit tested.
 */
object Convert {
    private val U = HashMap<String, Pair<String, Double>>()

    private fun reg(dim: String, f: Double, vararg names: String) = names.forEach { U[it] = dim to f }

    init {
        reg("length", 1e-3, "mm", "millimeter", "millimetre"); reg("length", 1e-2, "cm", "centimeter", "centimetre")
        reg("length", 1.0, "m", "meter", "metre"); reg("length", 1e3, "km", "kilometer", "kilometre", "k")
        reg("length", 0.0254, "in", "inch", "inches", "\""); reg("length", 0.3048, "ft", "foot", "feet", "'")
        reg("length", 0.9144, "yd", "yard"); reg("length", 1609.344, "mi", "mile"); reg("length", 1852.0, "nmi", "nautical mile")
        reg("mass", 1e-6, "mg", "milligram"); reg("mass", 1e-3, "g", "gram", "gramme"); reg("mass", 1.0, "kg", "kilogram", "kilo")
        reg("mass", 1000.0, "t", "tonne", "metric ton"); reg("mass", 0.028349523125, "oz", "ounce")
        reg("mass", 0.45359237, "lb", "lbs", "pound"); reg("mass", 6.35029318, "st", "stone")
        reg("volume", 1e-3, "ml", "milliliter", "millilitre"); reg("volume", 1e-2, "cl", "centiliter", "centilitre")
        reg("volume", 0.1, "dl", "deciliter"); reg("volume", 1.0, "l", "liter", "litre"); reg("volume", 1000.0, "m3", "cubic meter", "cubic metre")
        reg("volume", 0.00492892159375, "tsp", "teaspoon"); reg("volume", 0.01478676478125, "tbsp", "tablespoon")
        reg("volume", 0.2365882365, "cup"); reg("volume", 0.0295735295625, "floz", "fl oz", "fluid ounce")
        reg("volume", 0.473176473, "pt", "pint"); reg("volume", 0.946352946, "qt", "quart")
        reg("volume", 3.785411784, "gal", "gallon", "us gallon"); reg("volume", 4.54609, "imperial gallon", "uk gallon")
        reg("volume", 0.56826125, "uk pint", "imperial pint")
        reg("area", 1.0, "m2", "sqm", "square meter", "square metre"); reg("area", 1e6, "km2", "square kilometer", "square kilometre")
        reg("area", 1e4, "ha", "hectare"); reg("area", 4046.8564224, "acre"); reg("area", 0.09290304, "ft2", "sqft", "square foot", "square feet")
        reg("area", 2589988.110336, "mi2", "square mile")
        reg("speed", 1.0, "m/s", "mps", "meters per second"); reg("speed", 1 / 3.6, "km/h", "kmh", "kph", "kmph", "kilometers per hour", "kilometres per hour")
        reg("speed", 0.44704, "mph", "miles per hour"); reg("speed", 0.514444, "kn", "knot", "kt")
        reg("time", 1.0, "s", "sec", "second"); reg("time", 60.0, "min", "minute"); reg("time", 3600.0, "h", "hr", "hour")
        reg("time", 86400.0, "day"); reg("time", 604800.0, "week"); reg("time", 31557600.0, "year", "yr")
        reg("data", 1.0, "b", "byte"); reg("data", 1e3, "kb", "kilobyte"); reg("data", 1e6, "mb", "megabyte"); reg("data", 1e9, "gb", "gigabyte")
        reg("data", 1e12, "tb", "terabyte"); reg("data", 1024.0, "kib"); reg("data", 1024.0 * 1024, "mib"); reg("data", 1024.0 * 1024 * 1024, "gib")
        reg("energy", 1.0, "j", "joule"); reg("energy", 1e3, "kj", "kilojoule"); reg("energy", 4.184, "cal", "calorie")
        reg("energy", 4184.0, "kcal", "kilocalorie", "food calorie"); reg("energy", 3.6e6, "kwh", "kilowatt hour")
        reg("pressure", 1.0, "pa", "pascal"); reg("pressure", 1e3, "kpa"); reg("pressure", 1e5, "bar"); reg("pressure", 6894.757293168, "psi")
        reg("pressure", 101325.0, "atm", "atmosphere"); reg("pressure", 133.322387415, "mmhg")
        reg("power", 1.0, "w", "watt"); reg("power", 1e3, "kw", "kilowatt"); reg("power", 745.699872, "hp", "horsepower")
    }

    private val TEMPS = mapOf("c" to "C", "celsius" to "C", "centigrade" to "C", "f" to "F", "fahrenheit" to "F", "k" to "K", "kelvin" to "K")
    private val FUEL = mapOf("mpg" to "mpg", "us mpg" to "mpg", "miles per gallon" to "mpg", "l/100km" to "l100", "l/100 km" to "l100",
        "liters per 100 km" to "l100", "litres per 100 km" to "l100", "km/l" to "kml", "kmpl" to "kml")
    private val UNIT_LABEL = mapOf("C" to "°C", "F" to "°F", "K" to "K", "mpg" to "mpg", "l100" to "L/100 km", "kml" to "km/L")

    private val CURRENCY = mapOf(
        "usd" to "USD", "us dollar" to "USD", "us dollars" to "USD", "dollar" to "USD", "dollars" to "USD", "$" to "USD", "us$" to "USD", "buck" to "USD", "bucks" to "USD",
        "sgd" to "SGD", "singapore dollar" to "SGD", "singapore dollars" to "SGD", "s$" to "SGD", "sing dollar" to "SGD",
        "eur" to "EUR", "euro" to "EUR", "euros" to "EUR", "€" to "EUR", "gbp" to "GBP", "pound sterling" to "GBP", "pounds sterling" to "GBP",
        "british pound" to "GBP", "british pounds" to "GBP", "quid" to "GBP", "£" to "GBP", "sterling" to "GBP",
        "jpy" to "JPY", "yen" to "JPY", "japanese yen" to "JPY", "¥" to "JPY", "cny" to "CNY", "yuan" to "CNY", "rmb" to "CNY", "renminbi" to "CNY",
        "myr" to "MYR", "ringgit" to "MYR", "rm" to "MYR", "inr" to "INR", "rupee" to "INR", "rupees" to "INR", "indian rupee" to "INR",
        "aud" to "AUD", "australian dollar" to "AUD", "australian dollars" to "AUD", "a$" to "AUD", "cad" to "CAD", "canadian dollar" to "CAD",
        "canadian dollars" to "CAD", "nzd" to "NZD", "hkd" to "HKD", "hong kong dollar" to "HKD", "hong kong dollars" to "HKD",
        "chf" to "CHF", "swiss franc" to "CHF", "swiss francs" to "CHF", "franc" to "CHF", "francs" to "CHF", "krw" to "KRW", "won" to "KRW",
        "thb" to "THB", "baht" to "THB", "idr" to "IDR", "rupiah" to "IDR", "php" to "PHP", "peso" to "PHP", "philippine peso" to "PHP",
        "mxn" to "MXN", "mexican peso" to "MXN", "aed" to "AED", "dirham" to "AED", "dirhams" to "AED", "sek" to "SEK", "nok" to "NOK", "dkk" to "DKK",
        "zar" to "ZAR", "rand" to "ZAR", "brl" to "BRL", "real" to "BRL", "reais" to "BRL", "twd" to "TWD", "vnd" to "VND", "dong" to "VND",
        "try" to "TRY", "lira" to "TRY", "pln" to "PLN", "zloty" to "PLN",
    )

    /** Currency rates (per 1 USD) + source + date. */
    data class Rates(val rates: Map<String, Double>, val source: String, val date: String)

    fun unitKey(uIn: String): String {
        var u = DailyTime.clean(uIn, 40).lowercase().trim(' ', '.')
        u = u.replace("°", "").replace("degrees ", "").replace("degree ", "").replace("²", "2").replace("³", "3")
        u = u.replace(Regex("^(sq|square)\\s*(m|km|ft|mi)$"), "$22")
        u = u.replace(Regex("^cubic\\s*m$"), "m3")
        if (u in U || u in TEMPS || u in FUEL) return u
        if (u.endsWith("es") && u.dropLast(2) in U) return u.dropLast(2)
        if (u.endsWith("s") && u.dropLast(1) in U) return u.dropLast(1)
        return u
    }

    fun currencyCode(v: String): String? {
        val t = DailyTime.clean(v, 30).lowercase().trim(' ', '.')
        CURRENCY[t]?.let { return it }
        return if (Regex("[a-z]{3}").matches(t)) t.uppercase() else null
    }

    fun num(v: Any?): Double {
        if (v is Boolean) throw IllegalArgumentException("not a number")
        if (v is Number) { val d = v.toDouble(); if (!d.isFinite()) throw IllegalArgumentException("not finite"); return d }
        val s = (v?.toString() ?: "").trim().replace(",", "")
        if (!Regex("[-+]?(\\d+\\.?\\d*|\\.\\d+)(e[-+]?\\d+)?", RegexOption.IGNORE_CASE).matches(s)) throw IllegalArgumentException("not a number: ${s.take(40)}")
        return s.toDouble()
    }

    private fun temp(v: Double, a: String, b: String): Double {
        val c = when (a) { "C" -> v; "F" -> (v - 32) * 5 / 9; else -> v - 273.15 }
        return when (b) { "C" -> c; "F" -> c * 9 / 5 + 32; else -> c + 273.15 }
    }

    private fun fuel(v: Double, a: String, b: String): Double {
        if (v <= 0) throw IllegalArgumentException("fuel economy must be positive")
        val l100 = when (a) { "l100" -> v; "mpg" -> 235.214583 / v; else -> 100.0 / v }
        return when (b) { "l100" -> l100; "mpg" -> 235.214583 / l100; else -> 100.0 / l100 }
    }

    private val HERE = setOf("here", "local", "my time")

    /**
     * Converts; [rates] is called only for currency. [now] = the user's local now, [userZone] for "here".
     * Returns a map with kind/from/result/summary (+ rate, rates_source, rates_date | difference_h).
     */
    fun convert(value: Any?, from: String?, to: String?, now: ZonedDateTime, rates: () -> Rates): LinkedHashMap<String, Any?> {
        var fa = DailyTime.clean(from, 40); var ta = DailyTime.clean(to, 40)
        if (fa.isEmpty() || ta.isEmpty()) throw IllegalArgumentException("need from and to")
        val vs = DailyTime.clean(value, 40).lowercase()
        val za: ZoneId? = if (fa.lowercase() in HERE) now.zone else DailyTime.tzFor(fa)
        val zb: ZoneId? = if (ta.lowercase() in HERE) now.zone else DailyTime.tzFor(ta)
        val clockish = vs.isEmpty() || vs == "now" || vs == "current time" || DailyTime.clock(vs) != null
        if (za != null && zb != null && clockish && unitKey(fa) !in U && currencyCode(fa) == null) {
            val baseNow = now.withZoneSameInstant(za)
            val src = if (vs.isEmpty() || vs == "now" || vs == "current time") baseNow else {
                val (h, m) = DailyTime.clock(vs)!!
                baseNow.withHour(h).withMinute(m).withSecond(0).withNano(0)
            }
            val dst = src.withZoneSameInstant(zb)
            val dd = dst.toLocalDate().toEpochDay() - src.toLocalDate().toEpochDay()
            val diff = (dst.offset.totalSeconds - src.offset.totalSeconds) / 3600.0
            if (fa.lowercase() in HERE) fa = "your time"
            if (ta.lowercase() in HERE) ta = "your time"
            val hhmm = { z: ZonedDateTime -> "%02d:%02d".format(z.hour, z.minute) }
            val result = hhmm(dst) + when { dd > 0 -> " (next day)"; dd < 0 -> " (previous day)"; else -> "" }
            val dh = DailyTime.fmtNum(diff, 3)
            return linkedMapOf("kind" to "time_zone", "from" to "${hhmm(src)} $fa", "to" to "${hhmm(dst)} $ta", "result" to result,
                "difference_h" to dh, "summary" to "${hhmm(src)} in $fa is $result in $ta (${if (diff >= 0) "+" else ""}$dh h).")
        }
        val v = num(value)
        val ka = unitKey(fa); val kb = unitKey(ta)
        val ca = currencyCode(fa); val cb = currencyCode(ta)
        val sameUnitDim = U[ka] != null && U[kb] != null && U[ka]!!.first == U[kb]!!.first
        if (ca != null && cb != null && !sameUnitDim) {
            val r = rates()
            val ra = r.rates[ca] ?: throw IllegalArgumentException("unknown currency $ca")
            val rb = r.rates[cb] ?: throw IllegalArgumentException("unknown currency $cb")
            val res = v / ra * rb
            val rate = rb / ra
            val out = if (cb in setOf("JPY", "KRW", "IDR", "VND")) String.format(Locale.US, "%,.0f", res) else String.format(Locale.US, "%,.2f", res)
            return linkedMapOf("kind" to "currency", "from" to "${DailyTime.fmtNum(v, 10)} $ca", "result" to "$out $cb",
                "rate" to "1 $ca = ${DailyTime.fmtNum(rate, 5)} $cb", "rates_source" to r.source, "rates_date" to r.date,
                "summary" to "${DailyTime.fmtNum(v, 10)} $ca is about $out $cb (rate ${DailyTime.fmtNum(rate, 5)}, ${r.source}).")
        }
        if (ka in TEMPS && kb in TEMPS) {
            val a = TEMPS[ka]!!; val b = TEMPS[kb]!!
            val r = Math.round(temp(v, a, b) * 10) / 10.0
            val s = DailyTime.fmtNum(r, 6) + UNIT_LABEL[b]
            val f = DailyTime.fmtNum(v) + UNIT_LABEL[a]
            return linkedMapOf("kind" to "temperature", "from" to f, "result" to s, "summary" to "$f is $s.")
        }
        if (ka in FUEL && kb in FUEL) {
            val r = fuel(v, FUEL[ka]!!, FUEL[kb]!!)
            val s = DailyTime.fmtNum(r, 3) + " " + UNIT_LABEL[FUEL[kb]!!]
            val f = DailyTime.fmtNum(v) + " " + UNIT_LABEL[FUEL[ka]!!]
            return linkedMapOf("kind" to "fuel", "from" to f, "result" to s, "summary" to "$f is $s.")
        }
        val ua = U[ka]; val ub = U[kb]
        if (ua != null && ub != null) {
            if (ua.first != ub.first) throw IllegalArgumentException("cannot convert $fa (${ua.first}) to $ta (${ub.first})")
            val r = v * ua.second / ub.second
            val s = DailyTime.fmtNum(r, 4) + " " + ta
            val f = DailyTime.fmtNum(v, 10) + " " + fa
            return linkedMapOf("kind" to ua.first, "from" to f, "result" to s, "summary" to "$f is $s.")
        }
        throw IllegalArgumentException("unknown unit or currency: " + if (ua == null && ca == null && ka !in TEMPS) fa else ta)
    }

    val MOCK_RATES = Rates(mapOf("USD" to 1.0, "SGD" to 1.30, "EUR" to 0.92, "GBP" to 0.79, "JPY" to 150.0, "CNY" to 7.2, "MYR" to 4.4,
        "INR" to 84.0, "AUD" to 1.5, "CAD" to 1.37, "HKD" to 7.8, "CHF" to 0.88), "mock rates", "mock")
}
