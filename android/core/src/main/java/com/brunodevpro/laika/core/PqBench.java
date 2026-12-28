package com.brunodevpro.laika.core;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;

/**
 * PQ-Bench: avaliação de modelos minúsculos em português. Cada item é um quadrado 2x2 (dois contextos, duas
 * continuações trocadas); o modelo não responde, só se comparam as probabilidades. Mesma conta do avaliar.py do
 * pacote; os itens (resources/pqbench.tsv) não podem entrar no treino, senão a nota deixa de valer.
 * Nota: média da acurácia dos níveis 1 a 7, com 50% = 0 e 100% = 100.
 */
public final class PqBench {
    public static final String[] NIVEIS = {"Palavras", "Concordância local", "Concordância à distância",
            "Gramática dependente", "Semântica", "Conhecimento de mundo", "Rastrear o contexto", "Raciocínio simples"};

    public static final class Item {
        final int nivel;
        final String fenomeno, grupo;
        final String[] textos = new String[4]; // ax, ay, bx, by

        Item(String linha) {
            String[] c = linha.split("\t", -1);
            nivel = Integer.parseInt(c[0]);
            fenomeno = c[1];
            grupo = c[2];
            textos[0] = c[3] + c[5];
            textos[1] = c[3] + c[6];
            textos[2] = c[4] + c[5];
            textos[3] = c[4] + c[6];
        }
    }

    public static final class Resultado {
        public double nota, de, ate;
        /** Acurácia (0 a 100) de cada nível, na ordem de NIVEIS. */
        public final double[] niveis = new double[NIVEIS.length];
    }

    public static List<Item> itens() throws IOException {
        List<Item> l = new ArrayList<>();
        try (InputStream in = PqBench.class.getResourceAsStream("/pqbench.tsv")) {
            if (in == null) throw new IOException("faltam os itens da PQ-Bench");
            BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            for (String s; (s = r.readLine()) != null; ) if (!s.isEmpty()) l.add(new Item(s));
        }
        return l;
    }

    /**
     * Log-probabilidade total (com BOS) de cada texto. Os textos são ordenados pelos tokens, e o começo igual ao do
     * texto anterior não passa de novo pelo modelo (quase metade do trabalho).
     */
    static double[] logprobs(Modelo modelo, Tokenizador tok, List<String> textos, Armazem.Progresso p) {
        int bos = tok.id(Texto.EOT);
        if (bos < 0) bos = tok.id("[BOS]");
        int[][] ids = new int[textos.size()][];
        Integer[] ordem = new Integer[textos.size()];
        for (int i = 0; i < ids.length; i++) {
            int[] t = tok.codificar(textos.get(i));
            ids[i] = new int[t.length + 1];
            ids[i][0] = bos;
            System.arraycopy(t, 0, ids[i], 1, t.length);
            if (ids[i].length > modelo.block) ids[i] = Arrays.copyOf(ids[i], modelo.block);
            ordem[i] = i;
        }
        Arrays.sort(ordem, (a, b) -> Arrays.compare(ids[a], ids[b]));
        Modelo.Cache cache = modelo.novoCache();
        double[] soma = new double[ids.length], acumulada = new double[modelo.block + 1];
        int[] anterior = new int[0];
        int feitos = 0;
        for (int i : ordem) {
            int[] s = ids[i];
            int comum = 0;
            while (comum < s.length && comum < anterior.length && s[comum] == anterior[comum]) comum++;
            // acumulada[k] = soma dos tokens 1..k; para calcular o token k é preciso repassar o k-1.
            int de = Math.max(0, Math.min(comum, s.length - 1) - 1);
            cache.voltar(de);
            for (int k = de; k + 1 < s.length; k++) {
                float[] logits = modelo.avancar(cache, s, k, k + 1);
                acumulada[k + 1] = acumulada[k] + logprob(logits, s[k + 1]);
            }
            soma[i] = acumulada[s.length - 1];
            anterior = s;
            if (p != null) p.feito(++feitos, ids.length);
        }
        return soma;
    }

    private static double logprob(float[] logits, int alvo) {
        double max = Double.NEGATIVE_INFINITY, total = 0;
        for (float x : logits) max = Math.max(max, x);
        for (float x : logits) total += Math.exp(x - max);
        return logits[alvo] - max - Math.log(total);
    }

    private static double decisao(double certo, double errado) {
        return certo > errado + 1e-6 ? 1 : errado > certo + 1e-6 ? 0 : 0.5;
    }

    public static Resultado avaliar(Modelo modelo, Tokenizador tok, Armazem.Progresso p) throws IOException {
        List<Item> itens = itens();
        List<String> textos = new ArrayList<>();
        for (Item it : itens) textos.addAll(Arrays.asList(it.textos));
        return resumir(itens, logprobs(modelo, tok, textos, p));
    }

    static Resultado resumir(List<Item> itens, double[] lp) {
        // fenômeno ("nível/nome") -> grupo -> acurácias dos itens
        Map<String, Map<String, List<Double>>> fen = new LinkedHashMap<>();
        for (int k = 0; k < itens.size(); k++) {
            Item it = itens.get(k);
            double a = decisao(lp[4 * k], lp[4 * k + 1]), b = decisao(lp[4 * k + 3], lp[4 * k + 2]);
            fen.computeIfAbsent(it.nivel + "/" + it.fenomeno, x -> new LinkedHashMap<>())
                    .computeIfAbsent(it.grupo, x -> new ArrayList<>()).add((a + b) / 2);
        }
        List<Integer> niveis = new ArrayList<>();
        List<List<List<Double>>> grupos = new ArrayList<>();
        for (Map.Entry<String, Map<String, List<Double>>> e : fen.entrySet()) {
            niveis.add(Integer.parseInt(e.getKey().substring(0, e.getKey().indexOf('/'))));
            grupos.add(new ArrayList<>(e.getValue().values()));
        }
        Resultado r = new Resultado();
        r.nota = Math.max(0, nota(niveis, grupos, null, r.niveis));
        Random sorteio = new Random(0);
        double[] amostras = new double[1000];
        for (int i = 0; i < amostras.length; i++) amostras[i] = nota(niveis, grupos, sorteio, null);
        Arrays.sort(amostras);
        r.de = Math.max(0, amostras[(int) (0.025 * (amostras.length - 1))]);
        r.ate = Math.max(0, amostras[(int) (0.975 * (amostras.length - 1))]);
        return r;
    }

    /** Média dos níveis 1 a 7. sorteio != null: reamostra os grupos de cada fenômeno (intervalo de 95%). */
    private static double nota(List<Integer> niveis, List<List<List<Double>>> grupos, Random sorteio, double[] saida) {
        double[] soma = new double[NIVEIS.length];
        int[] quantos = new int[NIVEIS.length];
        for (int f = 0; f < grupos.size(); f++) {
            List<List<Double>> g = grupos.get(f);
            double s = 0;
            int n = 0;
            for (int i = 0; i < g.size(); i++) {
                for (double x : g.get(sorteio == null ? i : sorteio.nextInt(g.size()))) {
                    s += x;
                    n++;
                }
            }
            soma[niveis.get(f)] += s / n;
            quantos[niveis.get(f)]++;
        }
        double total = 0;
        int conta = 0;
        for (int nivel = 0; nivel < NIVEIS.length; nivel++) {
            if (quantos[nivel] == 0) continue;
            double a = soma[nivel] / quantos[nivel];
            if (saida != null) saida[nivel] = 100 * a;
            if (nivel > 0) { // o nível 0 (completar palavra) fica fora: contar palavras já acerta tudo
                total += 2 * a - 1;
                conta++;
            }
        }
        return 100 * total / conta;
    }
}
