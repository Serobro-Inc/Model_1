package com.serobro.coach.sensors.ble

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.ParcelUuid
import android.util.Log
import com.serobro.coach.core.BleEndpoint
import com.serobro.coach.sensors.FnirsProcessor
import com.serobro.coach.sensors.FnirsSample
import com.serobro.coach.sensors.FnirsSource
import com.serobro.coach.sensors.GazeSample
import com.serobro.coach.sensors.GazeSource
import com.serobro.coach.sensors.HeartSample
import com.serobro.coach.sensors.HeartSource
import com.serobro.coach.state.Mapping2D
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.channels.trySendBlocking
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.mapNotNull
import java.util.UUID

/**
 * Generic BLE GATT notification client: scans for a device (by address, name filter or advertised service), connects,
 * enables notifications on one characteristic and emits raw payloads. Reconnects automatically while collected.
 * Vendor specifics live only in the [PayloadParser] and the UUIDs from Settings.
 */
class GattNotifyClient(
    private val context: Context,
    private val serviceUuid: UUID,
    private val charUuid: UUID,
    private val nameFilter: String = "",
    private val address: String = "",
) {
    private val tag = "GattNotify"

    private fun hasPerms(): Boolean {
        val perms = if (Build.VERSION.SDK_INT >= 31) {
            listOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else listOf(Manifest.permission.ACCESS_COARSE_LOCATION)
        return perms.all { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }
    }

    @SuppressLint("MissingPermission")
    fun notifications(): Flow<Pair<ByteArray, Long>> = callbackFlow {
        val mgr = context.getSystemService(BluetoothManager::class.java)
        val adapter = mgr?.adapter
        if (adapter == null || !adapter.isEnabled || !hasPerms()) {
            Log.w(tag, "Bluetooth unavailable or permission missing")
            awaitClose { }
            return@callbackFlow
        }
        var gatt: BluetoothGatt? = null
        var closed = false
        val scanner = adapter.bluetoothLeScanner
        lateinit var scanCb: ScanCallback

        val gattCb = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                if (newState == BluetoothProfile.STATE_CONNECTED) {
                    g.requestConnectionPriority(BluetoothGatt.CONNECTION_PRIORITY_HIGH)
                    g.discoverServices()
                } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                    g.close()
                    if (gatt === g) gatt = null
                    if (!closed) {
                        Log.i(tag, "disconnected ($status), rescanning")
                        startScan(scanner, scanCb)
                    }
                }
            }

            override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                val ch = g.getService(serviceUuid)?.getCharacteristic(charUuid)
                if (ch == null) {
                    Log.w(tag, "characteristic $charUuid not found on ${g.device.address}")
                    return
                }
                g.setCharacteristicNotification(ch, true)
                val cccd = ch.getDescriptor(CCCD) ?: return
                val value = if (ch.properties and BluetoothGattCharacteristic.PROPERTY_INDICATE != 0 &&
                    ch.properties and BluetoothGattCharacteristic.PROPERTY_NOTIFY == 0
                ) BluetoothGattDescriptor.ENABLE_INDICATION_VALUE else BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                if (Build.VERSION.SDK_INT >= 33) {
                    g.writeDescriptor(cccd, value)
                } else {
                    @Suppress("DEPRECATION")
                    cccd.value = value
                    @Suppress("DEPRECATION")
                    g.writeDescriptor(cccd)
                }
            }

            override fun onCharacteristicChanged(g: BluetoothGatt, ch: BluetoothGattCharacteristic, value: ByteArray) {
                if (ch.uuid == charUuid) trySendBlocking(value to System.currentTimeMillis())
            }

            @Deprecated("API < 33")
            @Suppress("DEPRECATION")
            override fun onCharacteristicChanged(g: BluetoothGatt, ch: BluetoothGattCharacteristic) {
                if (Build.VERSION.SDK_INT < 33 && ch.uuid == charUuid) {
                    ch.value?.let { trySendBlocking(it.copyOf() to System.currentTimeMillis()) }
                }
            }
        }

        fun connect(dev: BluetoothDevice) {
            if (gatt != null) return
            gatt = dev.connectGatt(context, false, gattCb, BluetoothDevice.TRANSPORT_LE)
        }

        scanCb = object : ScanCallback() {
            override fun onScanResult(callbackType: Int, result: ScanResult) {
                val d = result.device
                val nameOk = nameFilter.isBlank() || (result.scanRecord?.deviceName ?: "").contains(nameFilter, ignoreCase = true)
                val addrOk = address.isBlank() || d.address.equals(address, ignoreCase = true)
                if (nameOk && addrOk) {
                    runCatching { scanner?.stopScan(this) }
                    connect(d)
                }
            }

            override fun onScanFailed(errorCode: Int) {
                Log.w(tag, "scan failed $errorCode")
            }
        }

        if (address.isNotBlank() && BluetoothAdapterCompat.isValidAddress(address)) {
            connect(adapter.getRemoteDevice(address))
        } else {
            startScan(scanner, scanCb)
        }

        awaitClose {
            closed = true
            runCatching { scanner?.stopScan(scanCb) }
            runCatching { gatt?.disconnect(); gatt?.close() }
        }
    }

    @SuppressLint("MissingPermission")
    private fun startScan(scanner: android.bluetooth.le.BluetoothLeScanner?, cb: ScanCallback) {
        scanner ?: return
        val filters = if (nameFilter.isBlank() && address.isBlank()) listOf(ScanFilter.Builder().setServiceUuid(ParcelUuid(serviceUuid)).build()) else emptyList()
        val settings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
        runCatching { scanner.startScan(filters, settings, cb) }.onFailure { Log.w(tag, "startScan", it) }
    }

    companion object {
        val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

        /** Accepts full UUIDs or 16-bit short forms like "180D" / "0x2A37". */
        fun uuid(s: String): UUID? {
            val t = s.trim().removePrefix("0x").removePrefix("0X")
            if (t.isEmpty()) return null
            return runCatching {
                if (t.length == 4) UUID.fromString("0000${t.lowercase()}-0000-1000-8000-00805f9b34fb") else UUID.fromString(t)
            }.getOrNull()
        }
    }
}

private object BluetoothAdapterCompat {
    fun isValidAddress(a: String) = android.bluetooth.BluetoothAdapter.checkBluetoothAddress(a.uppercase())
}

/** Standard BLE Heart Rate profile (0x180D / 0x2A37), works with any chest strap or watch that exposes it. */
class BleHeartRateSource(context: Context, nameFilter: String = "") : HeartSource {
    private val client = GattNotifyClient(
        context, GattNotifyClient.uuid("180D")!!, GattNotifyClient.uuid("2A37")!!, nameFilter,
    )
    override val samples: Flow<HeartSample> = client.notifications().mapNotNull { (b, t) ->
        HeartRateParser.parse(b)?.let { m ->
            HeartSample(m.bpm, m.rrMs, t, contactOk = !m.contactSupported || m.contactDetected)
        }
    }
}

/** Eye tracker over a vendor GATT characteristic; mapping comes from the 5-point calibration. */
class BleGazeSource(
    context: Context,
    endpoint: BleEndpoint,
    private val calibration: () -> Mapping2D?,
) : GazeSource {
    private val parser = ParserRegistry.gaze(endpoint.parser)
    private val client = GattNotifyClient(
        context,
        GattNotifyClient.uuid(endpoint.serviceUuid) ?: UUID(0, 0),
        GattNotifyClient.uuid(endpoint.characteristicUuid) ?: UUID(0, 0),
        endpoint.deviceNameFilter, endpoint.deviceAddress,
    )
    val configured = GattNotifyClient.uuid(endpoint.serviceUuid) != null && GattNotifyClient.uuid(endpoint.characteristicUuid) != null

    override val samples: Flow<GazeSample> = client.notifications().mapNotNull { (b, t) ->
        val s = parser.parse(b, t) ?: return@mapNotNull null
        if (s.calibrated) return@mapNotNull s
        val m = calibration() ?: return@mapNotNull s
        val (x, y) = m.map(s.eyeX, s.eyeY)
        s.copy(x = x.coerceIn(0f, 1f), y = y.coerceIn(0f, 1f), calibrated = true)
    }
}

/** fNIRS headband / glasses temple sensor over a vendor GATT characteristic. */
class BleFnirsSource(context: Context, endpoint: BleEndpoint) : FnirsSource {
    private val parser = ParserRegistry.fnirs(endpoint.parser)
    private val proc = FnirsProcessor()
    private val client = GattNotifyClient(
        context,
        GattNotifyClient.uuid(endpoint.serviceUuid) ?: UUID(0, 0),
        GattNotifyClient.uuid(endpoint.characteristicUuid) ?: UUID(0, 0),
        endpoint.deviceNameFilter, endpoint.deviceAddress,
    )
    override val samples: Flow<FnirsSample> = client.notifications().mapNotNull { (b, t) -> parser.parse(b, t) }.map { proc.process(it) }
}
