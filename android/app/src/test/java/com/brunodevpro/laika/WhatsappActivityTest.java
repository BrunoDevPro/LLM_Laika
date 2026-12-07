package com.brunodevpro.laika;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assume.assumeTrue;
import static org.robolectric.Shadows.shadowOf;

import android.os.Looper;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.brunodevpro.laika.core.Whatsapp;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.Duration;
import java.util.function.BooleanSupplier;

/**
 * A aba WhatsApp de ponta a ponta no PC (Robolectric): instala um zip do tools/exportar_whatsapp.py
 * (LAIKA_WHATSAPP_ZIP=<zip>; qualquer modelo serve, o de fábrica também), abre a tela, espera as sugestões, toca numa
 * palavra, envia e confere a conversa salva.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34)
public class WhatsappActivityTest {
    private static void esperar(BooleanSupplier ok, String oque) throws InterruptedException {
        long fim = System.currentTimeMillis() + 120_000;
        while (!ok.getAsBoolean()) {
            if (System.currentTimeMillis() > fim) throw new AssertionError("demorou demais: " + oque);
            Thread.sleep(50);
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(300));
        }
    }

    @Test
    public void semModeloMostraComoImportar() {
        WhatsappActivity.esquecerModelo();
        ActivityController<WhatsappActivity> c = Robolectric.buildActivity(WhatsappActivity.class).setup();
        LinearLayout msgs = c.get().findViewById(R.id.mensagens);
        assertTrue(((TextView) msgs.getChildAt(0)).getText().toString().contains("Nenhum modelo"));
        assertFalse(c.get().findViewById(R.id.campo).isEnabled());
        c.pause().stop().destroy();
    }

    @Test
    public void sugereEnviaESalva() throws Exception {
        String zip = System.getenv("LAIKA_WHATSAPP_ZIP");
        assumeTrue("defina LAIKA_WHATSAPP_ZIP", zip != null && new File(zip).exists());
        File pasta = WhatsappActivity.pastaModelo(RuntimeEnvironment.getApplication());
        pasta.getParentFile().mkdirs();
        try (FileInputStream in = new FileInputStream(zip)) {
            Whatsapp.instalar(in, pasta);
        }
        WhatsappActivity.esquecerModelo();

        ActivityController<WhatsappActivity> c = Robolectric.buildActivity(WhatsappActivity.class).setup();
        WhatsappActivity a = c.get();
        LinearLayout palavras = a.findViewById(R.id.palavras);
        TextView falante = a.findViewById(R.id.falante);
        EditText campo = a.findViewById(R.id.campo);
        esperar(() -> palavras.getChildCount() > 0, "as primeiras sugestões");
        assertEquals("Rafael", falante.getText().toString());  // começa escrevendo como você (o "eu" do zip)
        assertEquals("Amigos", ((TextView) a.findViewById(R.id.titulo)).getText().toString());

        // Uma mensagem de outra pessoa não dá para escolher pelo diálogo aqui; escreve como você mesmo.
        campo.setText("bom dia");
        esperar(() -> palavras.getChildCount() > 0
                && a.findViewById(R.id.sugestao).getVisibility() == View.VISIBLE
                && !((TextView) a.findViewById(R.id.sugestao)).getText().toString().equals("…"), "as sugestões de 'bom dia'");
        String antes = campo.getText().toString();
        palavras.getChildAt(0).performClick();
        assertTrue(campo.getText().length() > antes.length());
        a.findViewById(R.id.sugestao).performClick();
        assertTrue(campo.getText().toString().startsWith("bom dia"));

        String enviado = campo.getText().toString().strip();
        a.findViewById(R.id.enviar).performClick();
        assertEquals("", campo.getText().toString());
        LinearLayout msgs = a.findViewById(R.id.mensagens);
        LinearLayout bolha = (LinearLayout) msgs.getChildAt(msgs.getChildCount() - 1);
        assertEquals(enviado, ((TextView) bolha.getChildAt(bolha.getChildCount() - 1)).getText().toString());
        esperar(() -> palavras.getChildCount() > 0, "as sugestões depois de enviar");

        c.pause();
        String salvo = new String(Files.readAllBytes(new File(pasta.getParentFile(), "conversa.json").toPath()),
                StandardCharsets.UTF_8);
        assertTrue(salvo, salvo.contains("\"Rafael\"") && salvo.contains("Amigos"));
        c.stop().destroy();
    }
}
