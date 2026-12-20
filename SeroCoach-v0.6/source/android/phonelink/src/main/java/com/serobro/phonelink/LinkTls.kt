package com.serobro.phonelink

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.math.BigInteger
import java.net.Socket
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Principal
import java.security.PrivateKey
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.util.Date
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLEngine
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.X509ExtendedKeyManager
import javax.security.auth.x500.X500Principal

/**
 * TLS for the link. The EC P-256 key never leaves the Android Keystore; the Keystore issues a self-signed certificate
 * for it. The glasses do not use CAs or host names: they pin the SHA-256 of this certificate by the 8-char prefix in the
 * pairing code. The token is a separate secret, kept in this app's private preferences.
 */
object LinkTls {
    private const val ALIAS = "sero_phonelink_tls_v1"
    private const val PREFS = "link"

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun ensureKey(ks: KeyStore) {
        if (ks.containsAlias(ALIAS)) return
        val now = System.currentTimeMillis()
        val g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        g.initialize(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                // NONE: Conscrypt signs the TLS handshake digest with NONEwithECDSA through the Keystore
                .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                .setCertificateSubject(X500Principal("CN=Sero Phone Link"))
                .setCertificateSerialNumber(BigInteger.valueOf(now))
                .setCertificateNotBefore(Date(now - 86_400_000L))
                .setCertificateNotAfter(Date(now + 20L * 365 * 86_400_000L))
                .build(),
        )
        g.generateKeyPair()
    }

    fun certificate(): X509Certificate {
        val ks = keyStore(); ensureKey(ks)
        return ks.getCertificate(ALIAS) as X509Certificate
    }

    fun fingerprint8(): String = LinkLogic.fingerprint8(certificate().encoded)

    fun token(ctx: Context): String {
        val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return p.getString("token", null) ?: LinkLogic.newToken().also { p.edit().putString("token", it).apply() }
    }

    fun newToken(ctx: Context): String = LinkLogic.newToken().also {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("token", it).apply()
    }

    fun pairingCode(ctx: Context): String = LinkLogic.pairingCode(token(ctx), fingerprint8())

    /** A new key + certificate (the glasses then need the new pairing code). */
    fun rotateKey() { runCatching { keyStore().deleteEntry(ALIAS) } }

    fun serverSocket(port: Int): SSLServerSocket {
        val ks = keyStore(); ensureKey(ks)
        val km = KsKeyManager(ks)
        val ctx = SSLContext.getInstance("TLS")
        ctx.init(arrayOf(km), null, null)
        val ss = ctx.serverSocketFactory.createServerSocket(port) as SSLServerSocket
        ss.enabledProtocols = ss.supportedProtocols.filter { it == "TLSv1.3" || it == "TLSv1.2" }.toTypedArray()
        ss.reuseAddress = true
        return ss
    }

    private class KsKeyManager(private val ks: KeyStore) : X509ExtendedKeyManager() {
        override fun getClientAliases(keyType: String?, issuers: Array<out Principal>?): Array<String>? = null
        override fun chooseClientAlias(keyType: Array<out String>?, issuers: Array<out Principal>?, socket: Socket?): String? = null
        override fun getServerAliases(keyType: String?, issuers: Array<out Principal>?): Array<String> = arrayOf(ALIAS)
        override fun chooseServerAlias(keyType: String?, issuers: Array<out Principal>?, socket: Socket?): String? =
            if (keyType == null || keyType.startsWith("EC")) ALIAS else null
        override fun chooseEngineServerAlias(keyType: String?, issuers: Array<out Principal>?, engine: SSLEngine?): String? =
            chooseServerAlias(keyType, issuers, null)
        override fun getCertificateChain(alias: String?): Array<X509Certificate> =
            ks.getCertificateChain(ALIAS).map { it as X509Certificate }.toTypedArray()
        override fun getPrivateKey(alias: String?): PrivateKey = ks.getKey(ALIAS, null) as PrivateKey
    }
}
