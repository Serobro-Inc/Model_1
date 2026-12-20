package com.serobro.coach.daily

import java.math.BigInteger
import kotlin.math.abs

/**
 * Safe calculator for the `calc` tool (shared/README.md: whitelist, NEVER eval). A small recursive-descent parser
 * over exact rationals (BigInteger fractions); irrational functions go through Double. Same input normalisation as
 * sim/daily.py: `X + Y%` = X*(1+Y/100), `Y% of X`, `^` -> power, `x`/`×` -> times, words (plus, minus, times, divided by,
 * squared, cubed, square root of). Limits: 200 chars, exponent <= 1000, |result| <= 1e30, nesting <= 40.
 * Pure Kotlin, unit tested.
 */
object Calc {
    data class Result(val expr: String, val result: String, val value: Double)

    /** Exact rational number n/d (d > 0, reduced). */
    data class Q(val n: BigInteger, val d: BigInteger = BigInteger.ONE) : Comparable<Q> {
        init { require(d.signum() != 0) }

        fun norm(): Q {
            var nn = n; var dd = d
            if (dd.signum() < 0) { nn = nn.negate(); dd = dd.negate() }
            val g = nn.gcd(dd)
            return if (g.signum() == 0 || g == BigInteger.ONE) Q(nn, dd) else Q(nn / g, dd / g)
        }

        operator fun plus(o: Q) = Q(n * o.d + o.n * d, d * o.d).norm()
        operator fun minus(o: Q) = Q(n * o.d - o.n * d, d * o.d).norm()
        operator fun times(o: Q) = Q(n * o.n, d * o.d).norm()
        operator fun div(o: Q): Q { if (o.n.signum() == 0) throw IllegalArgumentException("division by zero"); return Q(n * o.d, d * o.n).norm() }
        operator fun unaryMinus() = Q(n.negate(), d)
        fun toDouble(): Double = n.toDouble() / d.toDouble()
        val isInt get() = d == BigInteger.ONE
        override fun compareTo(other: Q): Int = (n * other.d).compareTo(other.n * d)
        fun abs() = if (n.signum() < 0) -this else this
        fun floorQ(): Q { val (q, r) = n.divideAndRemainder(d); return Q(if (r.signum() < 0) q - BigInteger.ONE else q) }
        fun ceilQ(): Q { val (q, r) = n.divideAndRemainder(d); return Q(if (r.signum() > 0) q + BigInteger.ONE else q) }

        companion object {
            fun of(d: Double): Q {
                if (!d.isFinite()) throw IllegalArgumentException("not a finite number")
                return fromDecimal(java.math.BigDecimal(d.toString()))
            }

            fun fromDecimal(b: java.math.BigDecimal): Q =
                if (b.scale() <= 0) Q(b.toBigIntegerExact()) else Q(b.unscaledValue(), BigInteger.TEN.pow(b.scale())).norm()
        }
    }

    private val LIMIT = Q(BigInteger.TEN.pow(30))

    fun prep(exprIn: String?): String {
        var s = (exprIn ?: "").trim().lowercase()
        if (s.length > 200) throw IllegalArgumentException("expression too long")
        s = s.replace('×', '*').replace('÷', '/').replace('−', '-').replace("^", "**")
        if (Regex("[\\d\\s.,x()+\\-*/%]+").matches(s)) s = s.replace('x', '*')
        s = s.replace(Regex("(?<=\\d),(?=\\d{3}\\b)"), "")
        s = s.replace(Regex("[$€£¥]"), "")
        s = s.replace(Regex("\\bpercent\\b"), "%")
        s = s.replace(Regex("(\\d+(?:\\.\\d+)?|\\))\\s*([+-])\\s*(\\d+(?:\\.\\d+)?)\\s*%(?!\\s*of)"), "$1*(1$2$3/100)")
        s = s.replace(Regex("(\\d+(?:\\.\\d+)?)\\s*%"), "($1/100)")
        // before "of" -> "*": "square root of 16" -> sqrt(16) (a small extension over sim/daily.py)
        s = s.replace(Regex("\\bsquare root of\\b"), "sqrt")
        s = s.replace(Regex("\\bsqrt\\s+(\\d+(?:\\.\\d+)?)"), "sqrt($1)")
        s = s.replace(Regex("\\bof\\b"), "*")
        s = s.replace(Regex("\\b(times|multiplied by)\\b"), "*")
        s = s.replace(Regex("\\b(divided by|over)\\b"), "/")
        s = s.replace(Regex("\\bplus\\b"), "+").replace(Regex("\\bminus\\b"), "-")
        s = s.replace(Regex("\\bsquared\\b"), "**2").replace(Regex("\\bcubed\\b"), "**3")
        s = s.replace(Regex("(\\d)\\s*\\("), "$1*(")
        return s
    }

    fun calc(expr: String?): Result {
        val s = prep(expr)
        if (s.isEmpty() || !Regex("[0-9a-z_.\\s+\\-*/%(),]+").matches(s)) {
            throw IllegalArgumentException("only numbers, + - * / ** %, brackets and sqrt/round/abs/min/max/log/ln/sin/cos/tan are allowed")
        }
        val p = Parser(tokenize(s))
        val v = p.parseAll()
        return Result(s, fmtExact(v), v.toDouble())
    }

    // ------------------------------------------------------------------------------------------------- tokenizer
    private sealed interface Tok
    private data class Num(val v: Q) : Tok
    private data class Id(val name: String) : Tok
    private data class Op(val op: String) : Tok

    private fun tokenize(s: String): List<Tok> {
        val out = ArrayList<Tok>()
        var i = 0
        while (i < s.length) {
            val c = s[i]
            when {
                c.isWhitespace() -> i++
                c.isDigit() || (c == '.' && i + 1 < s.length && s[i + 1].isDigit()) -> {
                    val m = Regex("(\\d+\\.?\\d*|\\.\\d+)(e[-+]?\\d+)?").find(s, i)!!
                    out += Num(Q.fromDecimal(java.math.BigDecimal(m.value)))
                    i = m.range.last + 1
                }
                c.isLetter() || c == '_' -> {
                    val m = Regex("[a-z_][a-z_0-9]*").find(s, i)!!
                    out += Id(m.value); i = m.range.last + 1
                }
                s.startsWith("**", i) -> { out += Op("**"); i += 2 }
                s.startsWith("//", i) -> { out += Op("//"); i += 2 }
                c in "+-*/%(),"  -> { out += Op(c.toString()); i++ }
                else -> throw IllegalArgumentException("unexpected '$c'")
            }
        }
        if (out.size > 120) throw IllegalArgumentException("expression too long")
        return out
    }

    private val FUNCS = setOf("sqrt", "abs", "round", "floor", "ceil", "min", "max", "ln", "log", "log10", "log2", "exp", "sin", "cos", "tan", "mod")

    private class Parser(val t: List<Tok>) {
        var i = 0
        var depth = 0

        fun parseAll(): Q {
            if (t.isEmpty()) throw IllegalArgumentException("empty expression")
            val v = expr()
            if (i != t.size) throw IllegalArgumentException("could not parse the expression")
            return v
        }

        private fun peekOp(vararg ops: String): String? = (t.getOrNull(i) as? Op)?.op?.takeIf { it in ops }

        private fun enter() { if (++depth > 40) throw IllegalArgumentException("too deeply nested") }

        fun expr(): Q {
            enter()
            var v = term()
            while (true) {
                val op = peekOp("+", "-") ?: break
                i++
                val r = term()
                v = check(if (op == "+") v + r else v - r)
            }
            depth--
            return v
        }

        fun term(): Q {
            var v = unary()
            while (true) {
                val op = peekOp("*", "/", "//", "%") ?: break
                i++
                val r = unary()
                v = check(
                    when (op) {
                        "*" -> v * r
                        "/" -> v / r
                        "//" -> { if (r.n.signum() == 0) throw IllegalArgumentException("division by zero"); (v / r).floorQ() }
                        else -> { if (r.n.signum() == 0) throw IllegalArgumentException("division by zero"); v - r * (v / r).floorQ() }
                    },
                )
            }
            return v
        }

        fun unary(): Q {
            val op = peekOp("+", "-")
            if (op != null) { i++; enter(); val v = unary(); depth--; return if (op == "-") -v else v }
            return power()
        }

        fun power(): Q {
            val base = atom()
            if (peekOp("**") != null) {
                i++
                enter()
                val e = unary() // right-associative, allows 2**-1
                depth--
                return check(pow(base, e))
            }
            return base
        }

        fun atom(): Q {
            when (val tok = t.getOrNull(i) ?: throw IllegalArgumentException("unexpected end")) {
                is Num -> { i++; return tok.v }
                is Op -> {
                    if (tok.op == "(") {
                        i++
                        val v = expr()
                        if (peekOp(")") == null) throw IllegalArgumentException("missing )")
                        i++
                        return v
                    }
                    throw IllegalArgumentException("unexpected '${tok.op}'")
                }
                is Id -> {
                    i++
                    when (tok.name) {
                        "pi" -> return Q.of(Math.PI)
                        "e" -> return Q.of(Math.E)
                    }
                    if (tok.name !in FUNCS || peekOp("(") == null) throw IllegalArgumentException("unsupported: ${tok.name}")
                    i++
                    val args = ArrayList<Q>()
                    if (peekOp(")") == null) {
                        args += expr()
                        while (peekOp(",") != null) { i++; args += expr() }
                    }
                    if (peekOp(")") == null) throw IllegalArgumentException("missing )")
                    i++
                    if (args.size !in 1..4) throw IllegalArgumentException("bad arguments for ${tok.name}")
                    return check(call(tok.name, args))
                }
            }
        }

        private fun call(f: String, a: List<Q>): Q = when (f) {
            "abs" -> a[0].abs()
            "min" -> a.min()
            "max" -> a.max()
            "mod" -> { val r = a.getOrNull(1) ?: throw IllegalArgumentException("mod needs 2 arguments"); if (r.n.signum() == 0) throw IllegalArgumentException("division by zero"); a[0] - r * (a[0] / r).floorQ() }
            "floor" -> a[0].floorQ()
            "ceil" -> a[0].ceilQ()
            "round" -> {
                val dp = a.getOrNull(1)?.toDouble()?.toInt() ?: 0
                if (dp !in -10..10) throw IllegalArgumentException("bad round digits")
                // banker's rounding like Python's round()
                Q.fromDecimal(java.math.BigDecimal(a[0].n).divide(java.math.BigDecimal(a[0].d), 40, java.math.RoundingMode.HALF_EVEN)
                    .setScale(dp, java.math.RoundingMode.HALF_EVEN))
            }
            "sqrt" -> { if (a[0].n.signum() < 0) throw IllegalArgumentException("square root of a negative number"); Q.of(kotlin.math.sqrt(a[0].toDouble())) }
            "ln" -> Q.of(positive(a[0], "ln").let { kotlin.math.ln(it) })
            "log", "log10" -> Q.of(kotlin.math.log10(positive(a[0], "log")))
            "log2" -> Q.of(kotlin.math.log2(positive(a[0], "log2")))
            "exp" -> Q.of(kotlin.math.exp(a[0].toDouble()))
            "sin" -> Q.of(kotlin.math.sin(a[0].toDouble()))
            "cos" -> Q.of(kotlin.math.cos(a[0].toDouble()))
            "tan" -> Q.of(kotlin.math.tan(a[0].toDouble()))
            else -> throw IllegalArgumentException("unsupported: $f")
        }

        private fun positive(q: Q, f: String): Double { val d = q.toDouble(); if (d <= 0) throw IllegalArgumentException("$f of a non-positive number"); return d }

        private fun pow(a: Q, b: Q): Q {
            val bd = b.toDouble()
            if (abs(bd) > 1000 || (abs(a.toDouble()) > 1e6 && abs(bd) > 50)) throw IllegalArgumentException("number too large")
            if (b.isInt) {
                val e = b.n.toInt()
                if (e >= 0) return Q(a.n.pow(e), a.d.pow(e))
                if (a.n.signum() == 0) throw IllegalArgumentException("division by zero")
                return Q(a.d.pow(-e), a.n.pow(-e)).norm()
            }
            if (a.n.signum() < 0) throw IllegalArgumentException("fractional power of a negative number")
            return Q.of(Math.pow(a.toDouble(), bd))
        }

        private fun check(q: Q): Q { if (q.abs() > LIMIT) throw IllegalArgumentException("number too large"); return q }
    }

    /** Exact decimal string: integers with thousands separators, else up to [maxDp] decimals (trailing zeros dropped). */
    fun fmtExact(q: Q, maxDp: Int = 10): String {
        if (q.isInt) return "%,d".format(java.util.Locale.US, q.n)
        val neg = q.n.signum() < 0
        val a = q.abs()
        // round half-even to maxDp first, like Python round(Fraction, n)
        val bd = java.math.BigDecimal(a.n).divide(java.math.BigDecimal(a.d), maxDp, java.math.RoundingMode.HALF_EVEN).stripTrailingZeros()
        val ip = bd.toBigInteger()
        val frac = bd.subtract(java.math.BigDecimal(ip)).toPlainString().removePrefix("0").removePrefix(".")
        val s = "%,d".format(java.util.Locale.US, ip) + if (frac.isNotEmpty() && frac.trimEnd('0').isNotEmpty()) "." + frac.trimEnd('0') else ""
        return (if (neg && s != "0") "-" else "") + s
    }
}
