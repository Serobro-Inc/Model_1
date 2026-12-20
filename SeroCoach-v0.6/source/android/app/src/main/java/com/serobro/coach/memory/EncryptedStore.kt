package com.serobro.coach.memory

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Local encrypted blob store: every file under filesDir/vault is AES-256-GCM encrypted with a non-exportable
 * Android Keystore key. Layout per file: [12-byte IV][ciphertext+tag]. Writes are atomic (tmp + rename).
 */
class EncryptedStore(context: Context) {
    private val dir = File(context.filesDir, "vault").apply { mkdirs() }

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return gen.generateKey()
    }

    @Synchronized
    fun write(name: String, data: ByteArray) {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, key())
        val out = c.iv + c.doFinal(data)
        val tmp = File(dir, "$name.tmp")
        tmp.writeBytes(out)
        val target = File(dir, name)
        if (!tmp.renameTo(target)) {
            target.delete(); tmp.renameTo(target)
        }
    }

    @Synchronized
    fun read(name: String): ByteArray? {
        val f = File(dir, name)
        if (!f.exists()) return null
        return try {
            val all = f.readBytes()
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, all, 0, 12))
            c.doFinal(all, 12, all.size - 12)
        } catch (e: Exception) {
            Log.w(TAG, "cannot decrypt $name (key reset?)", e)
            null
        }
    }

    fun writeText(name: String, s: String) = write(name, s.toByteArray(Charsets.UTF_8))
    fun readText(name: String): String? = read(name)?.toString(Charsets.UTF_8)

    @Synchronized
    fun delete(name: String) {
        File(dir, name).delete()
    }

    @Synchronized
    fun deleteAll() {
        dir.listFiles()?.forEach { it.delete() }
        runCatching { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS) }
    }

    fun names(): List<String> = dir.listFiles()?.map { it.name }?.filterNot { it.endsWith(".tmp") }.orEmpty()

    companion object {
        private const val TAG = "EncryptedStore"
        private const val ALIAS = "sero_vault_v1"
    }
}

/** API key and other secrets: EncryptedSharedPreferences (DESIGN section 7). */
object Secrets {
    private const val FILE = "sero_secrets"
    private const val KEY_API = "api_key"
    private const val KEY_HUB_TOKEN = "hub_token"
    private const val KEY_PHONE_CODE = "phone_link_code"

    private fun prefs(context: Context): SharedPreferences {
        val mk = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        return EncryptedSharedPreferences.create(
            context, FILE, mk,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }

    fun apiKey(context: Context): String = runCatching { prefs(context).getString(KEY_API, "") ?: "" }.getOrDefault("")

    fun setApiKey(context: Context, key: String) {
        runCatching { prefs(context).edit().putString(KEY_API, key.trim()).apply() }
    }

    /** Sero hub pairing token (X-Sero-Token), same encrypted prefs as the API key. */
    fun hubToken(context: Context): String = runCatching { prefs(context).getString(KEY_HUB_TOKEN, "") ?: "" }.getOrDefault("")

    fun setHubToken(context: Context, token: String) {
        runCatching { prefs(context).edit().putString(KEY_HUB_TOKEN, token.trim()).apply() }
    }

    /** Sero Phone Link pairing code (token + certificate pin), same encrypted prefs. */
    fun phoneLinkCode(context: Context): String = runCatching { prefs(context).getString(KEY_PHONE_CODE, "") ?: "" }.getOrDefault("")

    fun setPhoneLinkCode(context: Context, code: String) {
        runCatching { prefs(context).edit().putString(KEY_PHONE_CODE, code.trim()).apply() }
    }

    fun clear(context: Context) {
        runCatching { prefs(context).edit().clear().apply() }
    }
}
