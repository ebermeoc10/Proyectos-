package ec.goolnet.tecnicos;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.util.Base64;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient.FileChooserParams;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import androidx.core.content.FileProvider;

public class MainActivity extends Activity {
    private static final String URL_VERSION =
            "https://github.com/ebermeoc10/Proyectos-/releases/download/tecnicos-orange/version.json";
    private static final int PERM_UBIC = 1, PERM_FONDO = 2, PERM_NOTIF = 3;
    private static final int ELEGIR_FOTO = 20;
    private WebView web;
    private ValueCallback<Uri[]> fotoCallback;
    private Uri fotoCamara;
    private String fotoPendiente;   // foto tomada mientras Android cerró la app (se entrega al cargar la página)

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(0xFF3B7A8C);
        if (b != null && b.getString("fotoCamara") != null) fotoCamara = Uri.parse(b.getString("fotoCamara"));
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) { entregarFotoPendiente(); }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fotoCallback != null) fotoCallback.onReceiveValue(null);
                fotoCallback = cb;
                return elegirFoto(params != null && params.isCaptureEnabled());
            }
        });
        web.addJavascriptInterface(new Puente(), "Nativo");
        // Android 15 dibuja la app detrás de las barras y del teclado: se deja espacio para que
        // el teclado no tape los campos que el técnico está llenando.
        FrameLayout caja = new FrameLayout(this);
        caja.setBackgroundColor(0xFF3B7A8C);
        caja.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        if (Build.VERSION.SDK_INT >= 30) {
            caja.setOnApplyWindowInsetsListener((v, ins) -> {
                android.graphics.Insets i = ins.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        setContentView(caja);
        web.loadUrl("file:///android_asset/www/index.html");
        if (Prefs.logueado(this)) Programador.iniciarSiToca(this);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.evaluateJavascript("window.refrescar && window.refrescar()", null);
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.atras ? window.atras() : false", v -> {
            if (!"true".equals(v)) moveTaskToBack(true);
        });
    }

    private void js(String codigo) {
        runOnUiThread(() -> web.evaluateJavascript(codigo, null));
    }

    private void responder(String id, int codigo, String cuerpo) {
        js("window._resp(" + JSONObject.quote(id) + "," + codigo + "," + JSONObject.quote(cuerpo) + ")");
    }

    // ------------------------------------------------------------ foto de la casa

    /** Abre la cámara (o la galería) para la foto. */
    private boolean elegirFoto(boolean soloCamara) {
        try {
            File dir = new File(getCacheDir(), "fotos");
            if (!dir.exists()) dir.mkdirs();
            File[] viejas = dir.listFiles();
            if (viejas != null) for (File f : viejas) f.delete();
            File archivo = new File(dir, "foto_" + System.currentTimeMillis() + ".jpg");
            fotoCamara = FileProvider.getUriForFile(this, getPackageName() + ".fotos", archivo);
            Intent camara = new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE);
            camara.putExtra(android.provider.MediaStore.EXTRA_OUTPUT, fotoCamara);
            // El permiso de escribir la foto tiene que ir en ClipData; si no, varias cámaras
            // (Samsung, Xiaomi, Oppo) no pueden guardarla y la foto se pierde.
            camara.setClipData(ClipData.newRawUri("foto", fotoCamara));
            camara.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            if (soloCamara && camara.resolveActivity(getPackageManager()) != null) {
                startActivityForResult(camara, ELEGIR_FOTO);
                return true;
            }
            Intent galeria = new Intent(Intent.ACTION_GET_CONTENT);
            galeria.addCategory(Intent.CATEGORY_OPENABLE);
            galeria.setType("image/*");
            Intent elegir = Intent.createChooser(galeria, "Foto");
            elegir.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camara});
            startActivityForResult(elegir, ELEGIR_FOTO);
            return true;
        } catch (Exception e) {
            if (fotoCallback != null) fotoCallback.onReceiveValue(null);
            fotoCallback = null;
            return false;
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (fotoCamara != null) out.putString("fotoCamara", fotoCamara.toString());
    }

    @Override
    protected void onActivityResult(int code, int res, Intent data) {
        super.onActivityResult(code, res, data);
        if (code != ELEGIR_FOTO) return;
        Uri r = null;
        if (res == RESULT_OK) {
            if (data != null && data.getData() != null) r = data.getData();
            else if (fotoCamara != null) {
                File f = new File(new File(getCacheDir(), "fotos"), fotoCamara.getLastPathSegment());
                if (f.length() > 0) r = fotoCamara;
            }
        }
        if (fotoCallback != null) {
            fotoCallback.onReceiveValue(r == null ? null : new Uri[]{r});
            fotoCallback = null;
        } else if (r != null) {
            // Android cerró la app mientras la cámara estaba abierta: se entrega la foto a la página
            fotoPendiente = leerComoDataUrl(r);
            entregarFotoPendiente();
        }
    }

    private String leerComoDataUrl(Uri u) {
        try (InputStream in = getContentResolver().openInputStream(u)) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
            return "data:image/jpeg;base64," + Base64.encodeToString(bo.toByteArray(), Base64.NO_WRAP);
        } catch (Exception e) {
            return null;
        }
    }

    private void entregarFotoPendiente() {
        if (fotoPendiente == null || web == null) return;
        String f = fotoPendiente;
        web.evaluateJavascript("window.fotoRecuperada ? (window.fotoRecuperada(" + JSONObject.quote(f) + "), 1) : 0", v -> {
            if ("1".equals(v)) fotoPendiente = null;
        });
    }

    // ------------------------------------------------------------ permisos

    private boolean tiene(String p) { return checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }

    private boolean ubicOk() { return tiene(Manifest.permission.ACCESS_FINE_LOCATION); }

    private boolean fondoOk() {
        return Build.VERSION.SDK_INT < 29 || tiene(Manifest.permission.ACCESS_BACKGROUND_LOCATION);
    }

    private boolean notifOk() {
        return Build.VERSION.SDK_INT < 33 || tiene(Manifest.permission.POST_NOTIFICATIONS);
    }

    private boolean bateriaOk() {
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        return pm.isIgnoringBatteryOptimizations(getPackageName());
    }

    private boolean gpsOk() {
        LocationManager lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        try { return lm.isProviderEnabled(LocationManager.GPS_PROVIDER); } catch (Exception e) { return false; }
    }

    /** Pide, uno por uno, lo que falte. */
    private void siguientePermiso() {
        if (!ubicOk()) {
            requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION}, PERM_UBIC);
        } else if (!fondoOk()) {
            // En Android 11+ esto abre la pantalla donde se elige "Permitir todo el tiempo".
            requestPermissions(new String[]{Manifest.permission.ACCESS_BACKGROUND_LOCATION}, PERM_FONDO);
        } else if (!notifOk()) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, PERM_NOTIF);
        } else if (!bateriaOk()) {
            try {
                startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            }
        } else if (!gpsOk()) {
            startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS));
        }
        Programador.iniciarSiToca(this);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        super.onRequestPermissionsResult(code, perms, res);
        boolean dado = res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED;
        if (dado) siguientePermiso();
        else if (code == PERM_FONDO || code == PERM_UBIC) {
            // Si lo negó dos veces Android ya no muestra el cuadro: abrir ajustes de la app.
            if (!shouldShowRequestPermissionRationale(perms.length > 0 ? perms[0] : "")) abrirAjustesApp();
        }
        js("window.refrescar && window.refrescar()");
    }

    private void abrirAjustesApp() {
        startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:" + getPackageName())));
    }

    // ------------------------------------------------------------ puente JS

    private class Puente {
        @JavascriptInterface
        public String estado() {
            try {
                Context c = MainActivity.this;
                JSONObject o = new JSONObject();
                o.put("logueado", Prefs.logueado(c));
                o.put("nombre", Prefs.nombre(c));
                o.put("servidor", Prefs.servidor(c));
                o.put("en_horario", Prefs.enHorario(c));
                o.put("hora_inicio", Prefs.horaInicio(c));
                o.put("hora_fin", Prefs.horaFin(c));
                o.put("activo", RastreoService.activo);
                o.put("gps", gpsOk());
                o.put("permiso_ubicacion", ubicOk());
                o.put("permiso_fondo", fondoOk());
                o.put("permiso_notif", notifOk());
                o.put("bateria_libre", bateriaOk());
                o.put("pendientes", Prefs.cantidadPendiente(c));
                o.put("ultimo_envio", Prefs.ultimoEnvio(c));
                o.put("version", getPackageManager().getPackageInfo(getPackageName(), 0).versionName);
                o.put("version_code", getPackageManager().getPackageInfo(getPackageName(), 0).versionCode);
                return o.toString();
            } catch (Exception e) { return "{}"; }
        }

        @JavascriptInterface
        public void login(String id, String servidor, String usuario, String pin) {
            new Thread(() -> {
                try {
                    JSONObject b = new JSONObject();
                    b.put("usuario", usuario);
                    b.put("pin", pin);
                    Prefs.cerrarSesion(MainActivity.this);
                    Red.Resp r = Red.pedir(MainActivity.this, "POST", "/api/login", b.toString(), servidor);
                    if (r.codigo == 200) {
                        JSONObject j = new JSONObject(r.cuerpo);
                        Prefs.guardarSesion(MainActivity.this, servidor, j.getString("token"), j.optString("nombre"));
                        Prefs.guardarConfig(MainActivity.this, j.optJSONObject("config"));
                        runOnUiThread(MainActivity.this::siguientePermiso);
                    }
                    responder(id, r.codigo, r.cuerpo);
                } catch (Exception e) {
                    responder(id, 0, "{\"error\":\"Respuesta inválida del servidor\"}");
                }
            }).start();
        }

        @JavascriptInterface
        public void http(String id, String metodo, String ruta, String cuerpo) {
            new Thread(() -> {
                Red.Resp r = Red.pedir(MainActivity.this, metodo, ruta, cuerpo, null);
                if (r.codigo == 401) Prefs.cerrarSesion(MainActivity.this);
                responder(id, r.codigo, r.cuerpo);
            }).start();
        }

        @JavascriptInterface
        public void salir(String id) {
            new Thread(() -> {
                Red.pedir(MainActivity.this, "POST", "/api/salir", "{}", null);
                Prefs.cerrarSesion(MainActivity.this);
                stopService(new Intent(MainActivity.this, RastreoService.class));
                Programador.programar(MainActivity.this);
                responder(id, 200, "{}");
            }).start();
        }

        @JavascriptInterface
        public void arreglar() { runOnUiThread(MainActivity.this::siguientePermiso); }

        @JavascriptInterface
        public void abrirGps() { startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)); }

        @JavascriptInterface
        public void ajustesApp() { abrirAjustesApp(); }

        @JavascriptInterface
        public String ubicacion() {
            try {
                if (!ubicOk()) return "";
                LocationManager lm = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
                Location g = lm.getLastKnownLocation(LocationManager.GPS_PROVIDER);
                Location n = lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER);
                Location l = g == null ? n : (n == null ? g : (g.getTime() >= n.getTime() - 120_000 ? g : n));
                if (l == null || System.currentTimeMillis() - l.getTime() > 10 * 60_000) return "";
                return l.getLatitude() + "," + l.getLongitude();
            } catch (SecurityException e) { return ""; }
        }

        @JavascriptInterface
        public void mapa(String lat, String lng, String direccion) {
            Uri u = (lat != null && !lat.isEmpty())
                    ? Uri.parse("google.navigation:q=" + lat + "," + lng)
                    : Uri.parse("geo:0,0?q=" + Uri.encode(direccion + ", Machala"));
            try { startActivity(new Intent(Intent.ACTION_VIEW, u)); }
            catch (Exception e) {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:" + lat + "," + lng + "?q=" + lat + "," + lng)));
            }
        }

        @JavascriptInterface
        public void buscarVersion(String id) {
            new Thread(() -> {
                String t = Red.texto(URL_VERSION + "?t=" + System.currentTimeMillis());
                responder(id, t == null ? 0 : 200, t == null ? "{}" : t);
            }).start();
        }

        @JavascriptInterface
        public void actualizarApp(String url) {
            if (url == null || !url.startsWith("https://")) return;
            try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) {}
        }

        @JavascriptInterface
        public void llamar(String tel) {
            startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + tel)));
        }
    }
}
