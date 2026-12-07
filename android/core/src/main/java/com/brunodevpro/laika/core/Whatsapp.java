package com.brunodevpro.laika.core;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * Sugestões de mensagem do modo WhatsApp (célula 8 do Colab, docs/WHATSAPP.md): o prompt igual ao
 * data_utils.whatsapp_prompt do treino e, a partir do que já foi digitado, três próximas palavras e uma mensagem
 * inteira, como o tools/avaliar_whatsapp.py (geração gulosa; o primeiro token não pode ser o fim nem o espaço solto).
 *
 * O cache de atenção fica guardado entre as chamadas: a cada letra digitada, só os tokens que mudaram passam pelo
 * modelo (a conversa, que é a maior parte do prompt, é lida uma vez).
 */
public final class Whatsapp {
    public static final String PROXIMA = "Próxima mensagem: ";
    /** Primeira entrada do zip do modelo do WhatsApp (tools/exportar_whatsapp.py). */
    public static final String MARCA = "laika_whatsapp.json";
    public static final String MODELO = "modelo.bin", TOKENIZER = "tokenizer.txt";
    /** Mensagens anteriores no prompt, no máximo (o --max-contexto do tools/whatsapp.py). */
    public static final int MAX_ANTERIORES = 15;
    /** Tokens gerados no máximo para a mensagem inteira (o --max-novos da avaliação). */
    public static final int MAX_NOVOS = 24;
    /** Tokens no máximo para completar uma palavra. */
    static final int MAX_PALAVRA = 6;

    /** Uma mensagem da conversa: quem escreveu e o texto. */
    public static final class Mensagem {
        public final String nome, texto;

        public Mensagem(String nome, String texto) {
            this.nome = nome;
            this.texto = texto;
        }
    }

    /** O que mostrar: até 3 palavras (o texto a acrescentar ao que foi digitado) e a mensagem inteira sugerida. */
    public static final class Sugestoes {
        /** Texto a acrescentar ao campo para cada palavra sugerida (ex.: " amanhã" ou "ia" para completar "d"). */
        public final List<String> acrescimos = new ArrayList<>();
        /** A palavra como aparece no botão (a palavra inteira, mesmo quando completa uma começada). */
        public final List<String> palavras = new ArrayList<>();
        /** A mensagem inteira: o que foi digitado mais a continuação (vazio se não sugeriu nada). */
        public String mensagem = "";
        /** Mensagens anteriores que couberam no prompt. */
        public int anteriores;
    }

    /** Igual ao data_utils.whatsapp_prompt. falante null = sem o nome de quem escreve a próxima. */
    public static String prompt(String chat, boolean grupo, List<Mensagem> mensagens, String falante) {
        StringBuilder sb = new StringBuilder(grupo ? "WhatsApp, grupo \"" + chat + "\"" : "WhatsApp, conversa com " + chat);
        for (Mensagem m : mensagens) sb.append('\n').append('[').append(m.nome).append("] ").append(m.texto);
        // Sem falante (o padrão desde 07/12): "Próxima mensagem:" sozinho, o teclado unificado.
        return sb.append('\n').append(falante == null || falante.isEmpty() ? PROXIMA.strip() : PROXIMA + falante)
                .toString();
    }

    /** O texto inteiro que vai ao modelo: o prompt no formato do chat e o que já foi digitado (como a avaliação). */
    public static String entrada(String prompt, String digitado) {
        String d = digitado == null ? "" : digitado.strip();
        return Texto.USER + " " + prompt + " " + Texto.ASSISTANT + (d.isEmpty() ? "" : " " + d);
    }

    private final Modelo modelo;
    private final Tokenizador tok;
    private final int fim, espaco;
    private final int[] proibidos;
    /** Por token: o texto começa com espaço (começa uma palavra nova) ou tem quebra de linha. */
    private final boolean[] comecaPalavra, quebra;
    private final Modelo.Cache cache;
    private int[] noCache = new int[0];

    public Whatsapp(Modelo modelo, Tokenizador tok) {
        this.modelo = modelo;
        this.tok = tok;
        fim = tok.id(Texto.END);
        espaco = tok.id("Ġ");
        proibidos = new int[]{tok.id(Texto.USER), tok.id(Texto.ASSISTANT), tok.id(Texto.PAD), tok.id(Texto.EOT),
                tok.id("[UNK]")};
        int v = modelo.vocab;
        comecaPalavra = new boolean[v];
        quebra = new boolean[v];
        for (int t = 0; t < Math.min(v, tok.tamanhoVocab()); t++) {
            String s = tok.decodificar(new int[]{t});
            comecaPalavra[t] = !s.isEmpty() && Character.isWhitespace(s.charAt(0));
            quebra[t] = s.indexOf('\n') >= 0;
        }
        cache = modelo.novoCache();
    }

    /**
     * As mensagens mais recentes (até MAX_ANTERIORES) que cabem na janela com o que foi digitado e espaço para a
     * resposta; o prompt pronto fica em saida[0].
     */
    public List<Mensagem> caber(String chat, boolean grupo, List<Mensagem> conversa, String falante, String digitado,
                                String[] saida) {
        List<Mensagem> antes = new ArrayList<>(conversa.subList(Math.max(0, conversa.size() - MAX_ANTERIORES),
                conversa.size()));
        while (true) {
            String p = prompt(chat, grupo, antes, falante);
            if (antes.isEmpty() || tok.codificar(entrada(p, digitado)).length + MAX_NOVOS + 2 <= modelo.block) {
                saida[0] = p;
                return antes;
            }
            antes.remove(0);
        }
    }

    /**
     * As sugestões para o que já foi digitado. cancelado: para no meio (o usuário digitou mais uma letra).
     * Devolve null se foi cancelado.
     */
    public Sugestoes sugerir(String chat, boolean grupo, List<Mensagem> conversa, String falante, String digitado,
                             BooleanSupplier cancelado) {
        return sugerir(chat, grupo, conversa, falante, digitado, cancelado, null);
    }

    /** palavrasProntas: chamado assim que as palavras ficam prontas, antes da mensagem inteira (que demora mais). */
    public synchronized Sugestoes sugerir(String chat, boolean grupo, List<Mensagem> conversa, String falante,
                                          String digitado, BooleanSupplier cancelado,
                                          Consumer<Sugestoes> palavrasProntas) {
        Sugestoes r = new Sugestoes();
        String[] p = new String[1];
        r.anteriores = caber(chat, grupo, conversa, falante, digitado, p).size();
        String d = digitado == null ? "" : digitado;
        String limpo = d.strip();
        boolean vazio = limpo.isEmpty();
        boolean palavraNova = vazio || Character.isWhitespace(d.charAt(d.length() - 1));
        int[] ids = tok.codificar(entrada(p[0], d));
        if (ids.length >= modelo.block) return r;
        float[] base = ler(ids);
        int n = ids.length;

        // Três palavras: os três tokens mais prováveis que servem, cada um completado (guloso) até o fim da palavra.
        String fragmento = palavraNova ? "" : ultimaPalavra(limpo);
        float[] l = base.clone();
        proibir(l, vazio);
        for (int t = 0; t < l.length; t++) {
            if (l[t] == Float.NEGATIVE_INFINITY) continue;
            // Palavra nova: só tokens que começam uma. No meio de uma palavra, os dois: completar a palavra ou, se ela
            // já está completa ("eu"), a próxima.
            if ((palavraNova && !comecaPalavra[t]) || quebra[t] || t == fim || t == espaco) {
                l[t] = Float.NEGATIVE_INFINITY;  // o espaço sozinho não é uma palavra
            }
        }
        // Depois de "bom " o texto vai ao modelo sem o espaço do fim (como no treino): a palavra nova vem com o dela.
        for (int c : maiores(l, 3)) {
            if (cancelado != null && cancelado.getAsBoolean()) return null;
            List<Integer> seq = new ArrayList<>();
            seq.add(c);
            int[] estendido = Arrays.copyOf(ids, n + MAX_PALAVRA);
            estendido[n] = c;
            int m = n + 1;
            for (int k = 1; k < MAX_PALAVRA && m < modelo.block; k++) {
                float[] lk = modelo.avancar(cache, estendido, m - 1, m);
                proibir(lk, false);
                int prox = argmax(lk);
                if (prox == fim || comecaPalavra[prox] || quebra[prox]) break;
                estendido[m++] = prox;
            }
            cache.voltar(n);
            String cont = tok.decodificar(estendido, n, m);
            if (cont.indexOf('\uFFFD') >= 0) continue;  // um caractere ficou pela metade
            // Com o campo vazio ou terminado em espaço, sem o espaço da frente; no meio de uma palavra, a continuação
            // dela ("ia" em "d") ou a próxima com o espaço (" vou" depois de "eu").
            String acrescimo = palavraNova ? cont.stripLeading() : cont;
            String palavra = comecaPalavra[c] ? cont.strip() : (fragmento + cont).strip();
            if (palavra.isEmpty() || r.palavras.contains(palavra)) continue;
            r.palavras.add(palavra);
            r.acrescimos.add(acrescimo);
        }
        noCache = Arrays.copyOf(ids, n);
        if (palavrasProntas != null) palavrasProntas.accept(r);

        // A mensagem inteira: guloso até o <|end|>, sem repetir trechos de 6 tokens.
        int[] g = Arrays.copyOf(ids, n + MAX_NOVOS);
        int m = n;
        float[] lg = base.clone();
        for (int passo = 0; passo < MAX_NOVOS && m < modelo.block; passo++) {
            if (cancelado != null && cancelado.getAsBoolean()) {
                cache.voltar(n);
                return null;
            }
            if (passo > 0) lg = modelo.avancar(cache, g, m - 1, m);
            proibir(lg, passo == 0);
            int k = Laika.SEM_REPETIR_N - 1;
            for (int i = n; i + Laika.SEM_REPETIR_N <= m; i++) {
                boolean igual = true;
                for (int j = 0; j < k && igual; j++) igual = g[i + j] == g[m - k + j];
                if (igual) lg[g[i + k]] = Float.NEGATIVE_INFINITY;
            }
            int prox = argmax(lg);
            if (prox == fim) break;
            g[m++] = prox;
            // A mensagem acabou e o modelo começou a de outra pessoa ("\n[Ana] ..."): para.
            if (m - n >= 2 && tok.decodificar(g, Math.max(n, m - 3), m).contains("\n[")) break;
        }
        cache.voltar(n);
        String cont = tok.decodificar(g, n, m);
        int outra = cont.indexOf("\n[");
        if (outra >= 0) cont = cont.substring(0, outra);
        while (cont.endsWith("\uFFFD")) cont = cont.substring(0, cont.length() - 1);
        String msg = (limpo + (vazio ? cont.stripLeading() : cont)).strip();
        r.mensagem = msg.equals(limpo) ? "" : msg;
        return r;
    }

    /** Passa pelo modelo só o que mudou desde a última chamada e devolve os logits do último token. */
    private float[] ler(int[] ids) {
        int comum = 0;
        while (comum < noCache.length && comum < ids.length && noCache[comum] == ids[comum]) comum++;
        comum = Math.min(comum, Math.min(cache.tamanho(), ids.length - 1));
        cache.voltar(comum);
        float[] l = modelo.avancar(cache, ids, comum, ids.length);
        noCache = Arrays.copyOf(ids, ids.length);
        return l;
    }

    /**
     * Instala o zip do modelo do WhatsApp na pasta (substituindo o anterior só depois de tudo lido e conferido).
     * Devolve o laika_whatsapp.json lido.
     */
    @SuppressWarnings("unchecked")
    public static Map<String, Object> instalar(InputStream zip, File pasta) throws IOException {
        File tmp = new File(pasta.getParentFile(), pasta.getName() + ".novo");
        apagar(tmp);
        if (!tmp.mkdirs()) throw new IOException("não consegui criar " + tmp);
        Map<String, Object> info = null;
        boolean modelo = false, tokenizer = false;
        try {
            ZipInputStream z = new ZipInputStream(zip);
            byte[] buf = new byte[1 << 16];
            for (ZipEntry e; (e = z.getNextEntry()) != null; ) {
                String nome = e.getName();
                if (!nome.equals(MARCA) && !nome.equals(MODELO) && !nome.equals(TOKENIZER)) continue;
                File f = new File(tmp, nome);
                try (OutputStream out = new FileOutputStream(f)) {
                    for (int n; (n = z.read(buf)) > 0; ) out.write(buf, 0, n);
                }
                if (nome.equals(MARCA)) {
                    info = (Map<String, Object>) Json.ler(new String(Files.readAllBytes(f.toPath()),
                            StandardCharsets.UTF_8));
                }
                modelo |= nome.equals(MODELO);
                tokenizer |= nome.equals(TOKENIZER);
            }
            if (info == null || !modelo || !tokenizer) {
                throw new IOException("o zip do WhatsApp está incompleto (precisa de " + MARCA + ", " + MODELO + " e "
                        + TOKENIZER + ")");
            }
            // Confere os dois arquivos antes de trocar o modelo que já estava instalado.
            try (InputStream in = new java.io.FileInputStream(new File(tmp, TOKENIZER))) {
                new Tokenizador(in);
            }
            byte[] cab = new byte[8];
            try (InputStream in = new java.io.FileInputStream(new File(tmp, MODELO))) {
                if (in.read(cab) != 8 || !new String(cab, StandardCharsets.US_ASCII).startsWith("LAIKA00")) {
                    throw new IOException(MODELO + " não é um modelo do app");
                }
            }
            apagar(pasta);
            if (!tmp.renameTo(pasta)) throw new IOException("não consegui mover o modelo para " + pasta);
            return info;
        } finally {
            apagar(tmp);
        }
    }

    static void apagar(File f) {
        File[] filhos = f.listFiles();
        if (filhos != null) for (File c : filhos) apagar(c);
        f.delete();
    }

    /** Esquece o cache (outro modelo, ou a conversa mudou muito). */
    public synchronized void limpar() {
        cache.limpar();
        noCache = new int[0];
    }

    private void proibir(float[] l, boolean primeiro) {
        for (int t : proibidos) if (t >= 0 && t < l.length) l[t] = Float.NEGATIVE_INFINITY;
        if (primeiro) {
            if (fim >= 0) l[fim] = Float.NEGATIVE_INFINITY;
            if (espaco >= 0) l[espaco] = Float.NEGATIVE_INFINITY;
        }
    }

    static String ultimaPalavra(String s) {
        int i = s.length();
        while (i > 0 && !Character.isWhitespace(s.charAt(i - 1))) i--;
        return s.substring(i);
    }

    static int argmax(float[] l) {
        int b = 0;
        for (int t = 1; t < l.length; t++) if (l[t] > l[b]) b = t;
        return b;
    }

    /** Os k índices de maior valor (sem os -infinito), do maior para o menor. */
    static int[] maiores(float[] l, int k) {
        int[] idx = new int[k];
        int cheio = 0;
        for (int t = 0; t < l.length; t++) {
            if (l[t] == Float.NEGATIVE_INFINITY) continue;
            if (cheio < k || l[t] > l[idx[cheio - 1]]) {
                int p = cheio < k ? cheio++ : k - 1;
                while (p > 0 && l[idx[p - 1]] < l[t]) {
                    idx[p] = idx[p - 1];
                    p--;
                }
                idx[p] = t;
            }
        }
        return Arrays.copyOf(idx, cheio);
    }
}
