package com.brunodevpro.laika.core;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Sugestões do modo WhatsApp contra a referência em PyTorch (mesmo algoritmo, sem cache), com um modelo qualquer
 * (o de fábrica serve): LAIKA_WHATSAPP_REF=<casos.json> e LAIKA_ASSETS=<pasta com laika_chat.bin e tokenizer.txt>.
 * Os casos rodam em sequência na mesma instância, nas duas ordens: o cache guardado entre as chamadas não pode mudar
 * nada.
 */
class WhatsappTest {
    @Test
    void promptIgualAoDoTreino() {
        List<Whatsapp.Mensagem> ms = List.of(new Whatsapp.Mensagem("Ana", "bom dia gente"),
                new Whatsapp.Mensagem("Bruno", "bom dia!"));
        assertEquals("WhatsApp, grupo \"Família\"\n[Ana] bom dia gente\n[Bruno] bom dia!\nPróxima mensagem: Ana",
                Whatsapp.prompt("Família", true, ms, "Ana"));
        assertEquals("WhatsApp, conversa com Ana\nPróxima mensagem: Bruno",
                Whatsapp.prompt("Ana", false, List.of(), "Bruno"));
        assertEquals("WhatsApp, grupo \"Família\"\n[Ana] bom dia gente\n[Bruno] bom dia!\nPróxima mensagem:",
                Whatsapp.prompt("Família", true, ms, null));
        assertEquals("<|user|> p <|assistant|> bom d", Whatsapp.entrada("p", " bom d "));
        assertEquals("<|user|> p <|assistant|>", Whatsapp.entrada("p", "  "));
    }

    @Test
    @SuppressWarnings("unchecked")
    void sugestoesIguaisAoPyTorch() throws IOException {
        String ref = System.getenv("LAIKA_WHATSAPP_REF"), assets = System.getenv("LAIKA_ASSETS");
        assumeTrue(ref != null && assets != null, "defina LAIKA_WHATSAPP_REF e LAIKA_ASSETS");
        List<Object> casos = (List<Object>) Json.ler(new String(Files.readAllBytes(new File(ref).toPath()),
                StandardCharsets.UTF_8));
        Modelo m = new Modelo(new FileInputStream(new File(assets, "laika_chat.bin")), 4);
        Tokenizador t = new Tokenizador(new FileInputStream(new File(assets, "tokenizer.txt")));
        Whatsapp w = new Whatsapp(m, t);
        for (int volta = 0; volta < 2; volta++) {
            List<Object> ordem = new ArrayList<>(casos);
            if (volta == 1) Collections.reverse(ordem);
            for (Object o : ordem) {
                Map<String, Object> c = (Map<String, Object>) o;
                List<Whatsapp.Mensagem> conv = new ArrayList<>();
                for (Object x : (List<Object>) c.get("conversa")) {
                    List<Object> par = (List<Object>) x;
                    conv.add(new Whatsapp.Mensagem((String) par.get(0), (String) par.get(1)));
                }
                Whatsapp.Sugestoes s = w.sugerir((String) c.get("chat"), (Boolean) c.get("grupo"), conv,
                        (String) c.get("falante"), (String) c.get("digitado"), null);
                String caso = c.get("falante") + " / '" + c.get("digitado") + "'";
                assertEquals(c.get("palavras"), s.palavras, caso);
                assertEquals(c.get("acrescimos"), s.acrescimos, caso);
                assertEquals(c.get("mensagem"), s.mensagem, caso);
                assertEquals(((Number) c.get("anteriores")).intValue(), s.anteriores, caso);
            }
        }
    }

    static byte[] zip(boolean completo) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        try (ZipOutputStream z = new ZipOutputStream(b)) {
            z.putNextEntry(new ZipEntry(Whatsapp.MARCA));
            z.write("{\"formato\": 1, \"nome\": \"Teste\", \"eu\": \"Rafael\", \"conversas\": []}"
                    .getBytes(StandardCharsets.UTF_8));
            z.putNextEntry(new ZipEntry(Whatsapp.MODELO));
            z.write("LAIKA001 e o resto".getBytes(StandardCharsets.US_ASCII));
            if (completo) {
                z.putNextEntry(new ZipEntry(Whatsapp.TOKENIZER));
                z.write("vocab 1\na\nspecial 0\nmerges 0\n".getBytes(StandardCharsets.UTF_8));
            }
        }
        return b.toByteArray();
    }

    @Test
    void instalaOZipEReconheceOTipo(@TempDir File dir) throws IOException {
        assertEquals(Pacote.WHATSAPP, Pacote.tipo(new BufferedInputStream(new ByteArrayInputStream(zip(true)))));
        File pasta = new File(dir, "whatsapp/modelo");
        pasta.getParentFile().mkdirs();
        Map<String, Object> info = Whatsapp.instalar(new ByteArrayInputStream(zip(true)), pasta);
        assertEquals("Teste", info.get("nome"));
        assertTrue(new File(pasta, Whatsapp.MODELO).exists() && new File(pasta, Whatsapp.TOKENIZER).exists());
        // Um zip incompleto não estraga o modelo que já estava instalado.
        assertThrows(IOException.class, () -> Whatsapp.instalar(new ByteArrayInputStream(zip(false)), pasta));
        assertTrue(new File(pasta, Whatsapp.TOKENIZER).exists());
        assertFalse(new File(pasta.getParentFile(), "modelo.novo").exists());
    }
}
