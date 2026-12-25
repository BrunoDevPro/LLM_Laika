package com.brunodevpro.laika;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;

import java.util.List;

/**
 * Acompanha as execuções do Colab com o app fechado: serviço em primeiro plano que consulta o GitHub a cada
 * minuto, mostra o andamento numa notificação fixa e avisa (pedido do Drive, fim). Só as tarefas agendadas
 * ({@link ColabJob}) não bastam: com o app fechado o Android as adia até ele ser aberto de novo.
 */
public class ColabService extends Service {
    private static final String CANAL = "colab_andamento";
    private static final int ID = 22;
    private static final long INTERVALO = 60_000;

    private HandlerThread thread;
    private Handler fila;
    private PowerManager.WakeLock trava;
    private final Runnable consultar = this::consultar;

    /** Liga o acompanhamento. O Android pode recusar com o app em segundo plano; aí fica só a tarefa agendada. */
    static void iniciar(Context c) {
        try {
            c.startForegroundService(new Intent(c, ColabService.class));
        } catch (RuntimeException proibido) {
            // sem permissão para começar agora: o ColabJob continua consultando
        }
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationManager nm = getSystemService(NotificationManager.class);
        NotificationChannel ch = new NotificationChannel(CANAL, "Andamento do Colab", NotificationManager.IMPORTANCE_LOW);
        ch.setDescription("Notificação fixa enquanto uma execução do Colab é acompanhada");
        nm.createNotificationChannel(ch);
        thread = new HandlerThread("laika-colab-servico");
        thread.start();
        fila = new Handler(thread.getLooper());
        trava = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "laika:colab");
        trava.setReferenceCounted(false);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        Notification n = notificacao();
        if (Build.VERSION.SDK_INT >= 34) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(ID, n);
        trava.acquire(12L * 3600 * 1000);  // uma execução dura no máximo ~6 h
        fila.removeCallbacks(consultar);
        fila.post(consultar);
        return START_STICKY;
    }

    private void consultar() {
        boolean continuar;
        try {
            continuar = Colab.verificar(this);
        } catch (RuntimeException erro) {
            continuar = true;  // resposta estranha do GitHub: tenta de novo
        }
        if (!continuar) {
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return;
        }
        getSystemService(NotificationManager.class).notify(ID, notificacao());
        fila.postDelayed(consultar, INTERVALO);
    }

    private Notification notificacao() {
        List<Colab.Vigiada> l = Colab.vigiadas(this);
        String texto = "Acompanhando o Colab…";
        if (!l.isEmpty()) {
            Colab.Vigiada v = l.get(l.size() - 1);
            texto = v.ultimoTitulo != null && !v.ultimoTitulo.isEmpty() ? v.ultimoTitulo
                    : "Células " + v.celulas + ": pedidas " + Colab.ha(v.pedidaEm);
        }
        return new Notification.Builder(this, CANAL)
                .setSmallIcon(R.drawable.ic_notificacao)
                .setContentTitle(l.size() > 1 ? "Colab: " + l.size() + " execuções" : "Colab rodando")
                .setContentText(texto)
                .setStyle(new Notification.BigTextStyle().bigText(texto))
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, ColabActivity.class)
                        .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT))
                .build();
    }

    @Override
    public void onDestroy() {
        fila.removeCallbacks(consultar);
        thread.quitSafely();
        if (trava.isHeld()) trava.release();
        super.onDestroy();
    }
}
