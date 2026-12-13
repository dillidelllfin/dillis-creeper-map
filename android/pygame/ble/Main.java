package dev.dillis.microbit;

import android.Manifest;
import android.app.*;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.*;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;

/** Android owns BLE permissions and GATT callbacks. Pygame owns all drive controls. */
public final class Main extends Activity {
    static final UUID UART = UUID.fromString("6e400001-b5a3-f393-e0a9-e50e24dcca9e");
    static final UUID RX = UUID.fromString("6e400003-b5a3-f393-e0a9-e50e24dcca9e");
    static volatile String status = "Turn on your micro:bit, then scan.";
    static volatile boolean active;
    final Handler ui = new Handler(Looper.getMainLooper());
    final Set<String> seen = new HashSet<>();
    BluetoothLeScanner scanner;
    TextView info;
    Button scan;
    LinearLayout devices;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int margin = (int)(24 * getResources().getDisplayMetrics().density);
        box.setPadding(margin, margin, margin, margin);
        scroll.addView(box);
        setContentView(scroll);
        TextView title = new TextView(this);
        title.setText("Dillis BLE");
        title.setTextSize(30);
        box.addView(title);
        info = new TextView(this);
        info.setTextSize(21);
        info.setPadding(0, margin, 0, margin);
        box.addView(info);
        scan = new Button(this);
        scan.setText("Scan for micro:bits");
        scan.setOnClickListener(v -> scan());
        box.addView(scan);
        Button stop = new Button(this);
        stop.setText("Disconnect");
        stop.setOnClickListener(v -> {
            stopScan();
            devices.removeAllViews();
            status = "Disconnected";
            stopService(new Intent(this, Link.class));
        });
        box.addView(stop);
        devices = new LinearLayout(this);
        devices.setOrientation(LinearLayout.VERTICAL);
        box.addView(devices);
    }

    final Runnable refresh = new Runnable() {
        public void run() {
            info.setText(status);
            scan.setEnabled(!active);
            ui.postDelayed(this, 250);
        }
    };

    @Override public void onResume() { super.onResume(); refresh.run(); }
    @Override public void onPause() {
        ui.removeCallbacks(refresh);
        stopScan();
        super.onPause();
    }

    void scan() {
        String[] permissions = {Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT};
        for (String p : permissions) {
            if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) {
                status = "Allow Nearby devices, then tap Scan again.";
                requestPermissions(permissions, 1);
                return;
            }
        }
        stopScan();
        seen.clear();
        devices.removeAllViews();
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        scanner = adapter == null ? null : adapter.getBluetoothLeScanner();
        if (scanner == null) { status = "Enable Bluetooth and try again."; return; }
        status = "Scanning for 20 seconds…";
        scanner.startScan(results);
        ui.postDelayed(endScan, 20000);
    }

    final Runnable endScan = this::stopScan;
    void stopScan() {
        ui.removeCallbacks(endScan);
        if (scanner == null) return;
        try { scanner.stopScan(results); } catch (IllegalStateException | SecurityException ignored) {}
        scanner = null;
        status = seen.isEmpty() ? "No micro:bit found. Scan again." : "Select your micro:bit.";
    }

    final ScanCallback results = new ScanCallback() {
        @Override public void onScanFailed(int error) {
            stopScan();
            status = "Scan error " + error + ". Wait a minute, then retry.";
        }
        @Override public void onScanResult(int type, ScanResult result) {
            if (scanner == null || active) return;
            BluetoothDevice device = result.getDevice();
            String name = device.getName();
            if (name == null && result.getScanRecord() != null)
                name = result.getScanRecord().getDeviceName();
            if (name == null || !name.toLowerCase(Locale.ROOT).contains("micro")
                    || !seen.add(device.getAddress())) return;
            status = "Select your micro:bit.";
            Button item = new Button(Main.this);
            item.setText(name + "   " + device.getAddress());
            item.setOnClickListener(v -> {
                stopScan();
                devices.removeAllViews();
                scan.setEnabled(false);
                startForegroundService(new Intent(Main.this, Link.class).putExtra("board", device));
            });
            devices.addView(item);
        }
    };

    /** Keep the selected board connected when the user switches to Pydroid. */
    public static final class Link extends Service {
        volatile boolean closing;
        volatile ServerSocket server;
        volatile Socket client;
        volatile BluetoothGatt gatt;
        volatile BluetoothGattCharacteristic rx;
        final CountDownLatch discovered = new CountDownLatch(1);
        final BlockingQueue<Integer> writes = new LinkedBlockingQueue<>();
        Thread worker;

        @Override public IBinder onBind(Intent intent) { return null; }
        @Override public int onStartCommand(Intent intent, int flags, int id) {
            if (worker != null) return START_NOT_STICKY;
            active = true;
            status = "Connecting…";
            getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel("ble", "Robot connection", NotificationManager.IMPORTANCE_LOW));
            startForeground(1, new Notification.Builder(this, "ble")
                .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                .setContentTitle("Dillis BLE").setContentText("micro:bit connection active")
                .setOngoing(true).build());
            BluetoothDevice board = intent.getParcelableExtra("board", BluetoothDevice.class);
            worker = new Thread(() -> runLink(board), "microbit-uart");
            worker.start();
            return START_NOT_STICKY;
        }

        final BluetoothGattCallback callback = new BluetoothGattCallback() {
            @Override public void onConnectionStateChange(BluetoothGatt connection, int code, int state) {
                if (state == BluetoothProfile.STATE_CONNECTED && code == BluetoothGatt.GATT_SUCCESS
                        && connection.discoverServices()) return;
                rx = null;
                discovered.countDown();
                writes.offer(-1);
                close(client);
                close(server);
            }
            @Override public void onServicesDiscovered(BluetoothGatt connection, int code) {
                BluetoothGattService uart = connection.getService(UART);
                if (code == BluetoothGatt.GATT_SUCCESS && uart != null) rx = uart.getCharacteristic(RX);
                discovered.countDown();
            }
            @Override public void onCharacteristicWrite(BluetoothGatt connection,
                    BluetoothGattCharacteristic characteristic, int code) {
                writes.offer(code);
            }
        };

        // Android permits one pending write. Wait for its callback on the worker
        // thread, leaving both the UI and Bluetooth callback threads available.
        void write(String command) throws Exception {
            BluetoothGattCharacteristic dest = rx;
            if (dest == null) throw new IOException("Bluetooth disconnected");
            int mode = (dest.getProperties() & BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE) != 0
                ? BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
                : BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT;
            int result = gatt.writeCharacteristic(dest, (command + "#").getBytes(StandardCharsets.US_ASCII), mode);
            if (result != BluetoothStatusCodes.SUCCESS ||
                    !Integer.valueOf(BluetoothGatt.GATT_SUCCESS).equals(writes.poll(2, TimeUnit.SECONDS)))
                throw new IOException("UART write failed. Check board and pairing.");
        }

        // Only short ASCII frames are accepted. A dot is a local heartbeat,
        // never forwarded over Bluetooth. No arbitrary GATT access is exposed.
        static String frame(InputStream in) throws IOException {
            StringBuilder value = new StringBuilder();
            while (value.length() <= 4) {
                int b = in.read();
                if (b < 0) throw new EOFException();
                if (b == '#') return value.toString();
                value.append((char)b);
            }
            throw new IOException("Invalid command");
        }

        void runLink(BluetoothDevice board) {
            try {
                gatt = board.connectGatt(this, false, callback, BluetoothDevice.TRANSPORT_LE);
                if (gatt == null || !discovered.await(25, TimeUnit.SECONDS) || rx == null)
                    throw new IOException("Cannot open micro:bit UART. Check pairing and firmware.");
                write("stop");
                String pin = Integer.toString(1000 + new SecureRandom().nextInt(9000));
                server = new ServerSocket(18765, 1, InetAddress.getByName("127.0.0.1"));
                server.setSoTimeout(180000);
                for (int tries = 0; tries < 5 && !closing && rx != null; tries++) {
                    status = "Ready. Enter " + pin + " in Pygame within 3 minutes.";
                    client = server.accept();
                    try (Socket peer = client) {
                        peer.setSoTimeout(1500);
                        InputStream in = peer.getInputStream();
                        if (!pin.equals(frame(in))) {
                            peer.getOutputStream().write('N');
                            continue;
                        }
                        close(server);
                        status = "Pygame connected";
                        peer.getOutputStream().write('Y');
                        while (!closing && rx != null) {
                            String command = frame(in);
                            if (command.equals(".")) continue;
                            if (!Arrays.asList("w", "a", "s", "d", "stop").contains(command))
                                throw new IOException("Invalid direction");
                            write(command);
                        }
                        return;
                    }
                }
                throw new IOException("Session ended. Scan again.");
            } catch (Exception e) {
                if (!closing) status = e instanceof EOFException ? "Disconnected" :
                    "Session ended. " + e.getMessage();
            } finally {
                close(server);
                close(client);
                if (gatt != null) {
                    try { if (rx != null) write("stop"); } catch (Exception ignored) {}
                    gatt.close();
                }
                stopSelf();
            }
        }

        static void close(Closeable socket) {
            if (socket != null) try { socket.close(); } catch (IOException ignored) {}
        }
        @Override public void onDestroy() {
            closing = true;
            close(server);
            close(client);
            discovered.countDown();
            active = false;
            super.onDestroy();
        }
    }
}
