package com.brunodevpro.laika.core;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.function.ToIntFunction;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** As funções do data_utils.py usadas no chat (formato do prompt e escolha das palavras do RAG). */
public final class Texto {
    private Texto() {
    }

    public static final String USER = "<|user|>";
    public static final String ASSISTANT = "<|assistant|>";
    public static final String END = "<|end|>";
    public static final String EOT = "<|endoftext|>";
    public static final String PAD = "[PAD]";
    public static final int MAX_CONTEXT_WORDS = 80;
    /** Trocas anteriores que podem entrar no prompt ("memória de IA"), como o MAX_HISTORY do Python (janela < 1024). */
    public static final int MAX_HISTORY = 5;
    /** Janela >= 1024: o histórico entra em toda mensagem, até 8 trocas, com uma reserva de tokens que o Contexto do
     * RAG não toma (history_always, max_history e history_reserve do data_utils.py). */
    public static final int MAX_HISTORY_GRANDE = 8;
    public static final int JANELA_HISTORICO_SEMPRE = 1024;
    public static final int RESERVA_HISTORICO = 500;

    public static boolean historicoSempre(int bloco) {
        return bloco >= JANELA_HISTORICO_SEMPRE;
    }

    public static int maxHistorico(int bloco) {
        return historicoSempre(bloco) ? MAX_HISTORY_GRANDE : MAX_HISTORY;
    }

    public static int reservaHistorico(int bloco) {
        return historicoSempre(bloco) ? Math.min(RESERVA_HISTORICO, bloco / 4) : 0;
    }

    private static Set<String> conjunto(String palavras) {
        return new HashSet<>(Arrays.asList(palavras.trim().split("\\s+")));
    }

    static final Set<String> STOPWORDS = conjunto(
            "a o os as um uma uns umas de do da dos das em no na nos nas por pelo pela pelos pelas para pra pro com sem sob "
            + "sobre ate e ou mas nem que quem qual quais quanto quantos quanta quantas como onde aonde quando porque se nao sim "
            + "ja tambem muito muita muitos muitas mais menos tao tanto ser foi era sao eram sera estar esta estao estava ter tem "
            + "tinha ha haver fazer faz fez isso isto esse essa este aquele aquela aquilo ele ela eles elas eu tu voce voces vos "
            + "me te lhe meu minha meus minhas seu sua seus suas teu tua nosso nossa dele dela algum alguma alguns algumas todo "
            + "toda todos todas outro outra cada seja sejam pode podem posso sabe saber diga fale explique defina significa "
            + "significado conte fala diz dizer existe existem coisa coisas entao assim aqui ali favor obrigado obrigada ola oi "
            + "tipo vez vezes ano anos dia dias hoje ontem amanha agora sempre nunca qualquer cujo cuja onde "
            + "fica ficam ficou funciona funcionam acontece aconteceu chama chamado chamada serve servem");
    static final Set<String> PERSONAL = conjunto(
            "voce voces seu sua seus suas teu tua te laika eu meu minha meus minhas mim comigo contigo");
    /** Com estas palavras, "Laika" é a cadela do Sputnik 2, e não a IA (_LAIKA_CADELA do data_utils.py). */
    static final Set<String> LAIKA_CADELA = conjunto(
            "cadela cadelinha cachorra cachorrinha cao sputnik espaco espacial sovietica sovietico sovieticos uniao 1957 "
            + "orbita foguete nave cosmonauta astronauta animal russa russia moscou");
    /** "Você sabe o que é um vulcão?": o começo educado não torna a pergunta pessoal (_POLITE). */
    private static final Pattern EDUCADO = Pattern.compile(
            "^\\s*(?:(?:voce|vc|tu)\\s+(?:sabe|sabes|conhece|conheces|lembra)(?:\\s+(?:me\\s+)?(?:dizer|explicar|falar))?"
            + "|(?:(?:voce|vc)\\s+)?(?:pode|poderia|consegue)\\s+(?:me\\s+)?(?:dizer|explicar|falar|contar))\\b");
    static final Set<String> INSTRUCTIONS = conjunto(
            "corrija complete termine resuma continue escreva crie use cite conjugue passe transforme separe traduza "
            + "classifique calcule conte faca leia vamos apresente");

    /**
     * Flag para \s, \b e \d entenderem Unicode como no Python. No Android a regex (ICU) já é Unicode
     * e não aceita essa flag (dá erro), então ela só é usada fora do Android.
     */
    public static final int UNICODE = "Dalvik".equals(System.getProperty("java.vm.name"))
            ? 0 : Pattern.UNICODE_CHARACTER_CLASS;

    private static final Pattern PALAVRA = Pattern.compile("[a-z0-9]+");

    /** Minúsculas e sem acentos (para comparar palavras). */
    public static String normalizar(String texto) {
        String d = Normalizer.normalize(texto.toLowerCase(Locale.ROOT), Normalizer.Form.NFKD);
        StringBuilder sb = new StringBuilder(d.length());
        for (int i = 0; i < d.length(); i++) {
            char c = d.charAt(i);
            int tipo = Character.getType(c);
            if (tipo != Character.NON_SPACING_MARK && tipo != Character.ENCLOSING_MARK
                    && tipo != Character.COMBINING_SPACING_MARK) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    public static List<String> palavras(String texto) {
        List<String> r = new ArrayList<>();
        Matcher m = PALAVRA.matcher(normalizar(texto));
        while (m.find()) r.add(m.group());
        return r;
    }

    private static boolean soLetras(String w) {
        for (int i = 0; i < w.length(); i++) if (!Character.isLetter(w.charAt(i))) return false;
        return !w.isEmpty();
    }

    private static boolean soDigitos(String w) {
        for (int i = 0; i < w.length(); i++) if (!Character.isDigit(w.charAt(i))) return false;
        return !w.isEmpty();
    }

    /** Palavras que valem para a busca: sem stopwords, com 3+ letras (ou números longos). */
    public static List<String> palavrasDeConteudo(String texto) {
        Set<String> vistas = new LinkedHashSet<>();
        for (String w : palavras(texto)) {
            if (STOPWORDS.contains(w) || vistas.contains(w)) continue;
            if ((soLetras(w) && w.length() >= 3) || (soDigitos(w) && w.length() >= 3)) vistas.add(w);
        }
        return new ArrayList<>(vistas);
    }

    /** str.split() do Python: separa por qualquer espaço em branco e ignora vazios. */
    public static String[] separar(String s) {
        String t = aparar(s);
        return t.isEmpty() ? new String[0] : ESPACOS.split(t);
    }

    private static final Pattern ESPACOS = Pattern.compile("\\s+", UNICODE);

    /** str.strip() do Python (String.strip() só existe a partir do Android 13). */
    public static String aparar(String s) {
        int a = 0, b = s.length();
        while (a < b && espaco(s.charAt(a))) a++;
        while (b > a && espaco(s.charAt(b - 1))) b--;
        return s.substring(a, b);
    }

    static boolean espaco(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c);
    }

    private static String tirarPontas(String s, String chars) {
        int a = 0, b = s.length();
        while (a < b && chars.indexOf(s.charAt(a)) >= 0) a++;
        while (b > a && chars.indexOf(s.charAt(b - 1)) >= 0) b--;
        return s.substring(a, b);
    }

    /** "Faça um texto sobre X", "Me conte sobre X": o assunto é X (o _TOPIC do data_utils.py). */
    private static final Pattern TOPICO = Pattern.compile(
            "(?:^|\\s)(?:sobre|a respeito d[eoa]s?|acerca d[eoa]s?)\\s+(.+)$",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE | UNICODE);

    /** O assunto de um pedido como "Faça um texto sobre planárias." ("planárias"), ou null (request_topic). */
    public static String assuntoDoPedido(String pergunta) {
        java.util.regex.Matcher m = TOPICO.matcher(aparar(pergunta));
        if (!m.find()) return null;
        String assunto = tirarPontas(m.group(1), " .!?;:");
        return palavrasDeConteudo(assunto).isEmpty() ? null : assunto;
    }

    private static final String NOME_PONTAS = ".,;:!?¿¡\"'()[]«»“”‘’";
    private static final Set<String> LIGACOES_NOME = conjunto("de da do dos das e");

    /**
     * O nome próprio mais longo da pergunta ("Santos Dumont" em "O que Santos Dumont inventou?"), ou null
     * (question_name). A primeira palavra só conta se a seguinte também for nome.
     */
    public static String nomeDaPergunta(String pergunta) {
        String[] brutas = separar(pergunta);
        boolean[] nome = new boolean[brutas.length];
        for (int i = 0; i < brutas.length; i++) {
            String w = tirarPontas(brutas[i], NOME_PONTAS);
            nome[i] = !w.isEmpty() && Character.isUpperCase(w.charAt(0)) && !STOPWORDS.contains(normalizar(w));
        }
        if (brutas.length == 1 || (brutas.length > 1 && !nome[1])) nome[0] = false;
        List<List<String>> trechos = new ArrayList<>();
        List<String> atual = new ArrayList<>(), ligacoes = new ArrayList<>();
        for (int i = 0; i < brutas.length; i++) {
            String bruta = brutas[i], w = tirarPontas(bruta, NOME_PONTAS);
            if (nome[i]) {
                atual.addAll(ligacoes);
                atual.add(w);
                ligacoes.clear();
            } else if (!atual.isEmpty() && LIGACOES_NOME.contains(w)) {
                ligacoes.add(w);
            } else {
                if (!atual.isEmpty()) trechos.add(atual);
                atual = new ArrayList<>();
                ligacoes.clear();
            }
            // Pontuação depois da palavra fecha o nome.
            if (!atual.isEmpty() && NOME_PONTAS.indexOf(bruta.charAt(bruta.length() - 1)) >= 0) {
                trechos.add(atual);
                atual = new ArrayList<>();
                ligacoes.clear();
            }
        }
        if (!atual.isEmpty()) trechos.add(atual);
        List<String> maior = null;
        for (List<String> t : trechos) if (maior == null || t.size() > maior.size()) maior = t;
        if (maior == null) return null;
        String r = String.join(" ", maior);
        return palavrasDeConteudo(r).isEmpty() ? null : r;
    }

    /** Gatilho de resposta longa (LONG_TRIGGER do data_utils.py), que a opção "Respostas longas" do app acrescenta. */
    public static final String GATILHO_LONGO = "Resposta longa.";

    /** O pedido de título de um chat (o fine-tuning tem exemplos com esta frase: gerar_pergeresp.titulos_sections). */
    public static final String PEDIDO_TITULO = "Dê um título curto para esta conversa: ";

    /**
     * O título que a IA gerou, limpo (primeira linha, sem aspas nem ponto final, até 6 palavras e 40 letras). Se veio
     * vazio ou estranho (pergunta, frase longa), usa o começo da primeira mensagem do usuário.
     */
    public static String limparTitulo(String gerado, String pergunta) {
        String t = gerado == null ? "" : gerado.trim();
        int nl = t.indexOf('\n');
        if (nl >= 0) t = t.substring(0, nl).trim();
        t = t.replaceAll("^[\"'“”«»*\\s]+|[\"'“”«»*.!:;,\\s]+$", "");
        String[] palavras = t.split("\\s+");
        boolean ruim = t.isEmpty() || t.endsWith("?") || palavras.length > 6 || t.length() > 40
                || t.toLowerCase(Locale.ROOT).startsWith("dê um título");
        if (ruim) {
            t = pergunta == null ? "" : pergunta.trim().replaceAll("\\s+", " ").replaceAll("[?.!]+$", "");
            if (t.length() > 40) {
                int corte = t.lastIndexOf(' ', 40);
                t = t.substring(0, corte > 15 ? corte : 40) + "…";
            }
        }
        if (t.isEmpty()) return Chats.SEM_TITULO;
        return Character.toUpperCase(t.charAt(0)) + t.substring(1);
    }

    private static final Pattern GATILHOS = Pattern.compile(
            "\\b(?:explique melhor|explica melhor|resposta longa|responda com detalhes)\\b[.:!,]?",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE | UNICODE);

    /** A pergunta sem o gatilho de resposta longa, para a busca e a memória (without_trigger). */
    public static String semGatilho(String pergunta) {
        String resto = tirarPontas(aparar(ESPACOS.matcher(GATILHOS.matcher(pergunta).replaceAll(" ")).replaceAll(" ")), " ,");
        return !palavrasDeConteudo(resto).isEmpty() || resto.length() > 3 ? resto : pergunta;
    }

    /** A mensagem pede uma resposta longa? (wants_long) */
    public static boolean querLonga(String pergunta) {
        return GATILHOS.matcher(pergunta).find();
    }

    private static final Set<String> SEGUE_PALAVRAS = conjunto(
            "isso isto disso disto nisso nisto esse essa esses essas desse dessa desses dessas nesse nessa nesses nessas "
            + "aquilo aquele aquela aqueles aquelas daquilo daquele daquela naquilo naquele naquela "
            + "ele ela eles elas dele dela deles delas nele nela neles nelas "
            + "mesmo mesma anterior disse falou falamos falando mencionou perguntei respondeu "
            + "continue continua continuar prossiga repita repete repetir novamente");
    private static final Set<String> SEGUE_INICIOS = conjunto("e mas entao tambem");
    private static final String[] SEGUE_FRASES = {"explique melhor", "explica melhor", "fale mais", "conte mais",
            "diga mais", "mais detalhes", "outro exemplo", "outra vez", "de novo", "nao entendi", "o que voce quis dizer",
            "resposta longa", "responda com detalhes"}; // o gatilho sozinho ("Resposta longa.") pede mais da anterior
    /** Palavras "genéricas" (_FOLLOW_GENERIC): "Foi em que mês?", "Quem era o líder?" dependem da anterior. */
    private static final Set<String> SEGUE_GENERICAS = conjunto(
            "mes meses dia dias ano anos data datas seculo seculos hora horas epoca periodo exatamente lider lideres chefe "
            + "responsavel responsaveis motivo motivos causa causas razao culpa culpado autor autores rei rainha presidente "
            + "imperador governante comandante resultado consequencia consequencias certeza exato direito governava governavam reinava comandava mandava liderou");
    private static final Set<String> SOCIAIS = conjunto(
            "oi ola ei opa obrigado obrigada valeu tchau ate logo bom boa dia tarde noite tudo bem beleza ok certo legal "
            + "show otimo sim nao kkk kkkk haha blz");

    /**
     * A mensagem depende da conversa anterior? (follows_up do data_utils.py). A memória de IA só põe o
     * histórico no prompt nesses casos ("E da Itália?", "Por quê?", "Quem foi ele?").
     */
    /**
     * Curta e só com palavras genéricas: "Foi em que mês?", "Quem era o líder?" (generic_follow_up do
     * data_utils.py). Depende da conversa anterior e não vai para o RAG; definições ("O que é um século?") não contam.
     */
    public static boolean seguimentoGenerico(String pergunta) {
        List<String> ws = new ArrayList<>();
        for (String w : separar(normalizar(pergunta))) {
            String limpa = tirarPontas(w, NOME_PONTAS);
            if (!limpa.isEmpty()) ws.add(limpa);
        }
        if (ws.isEmpty() || ws.size() > 6) return false;
        String inicio = String.join(" ", ws.subList(0, Math.min(3, ws.size())));
        if (inicio.equals("o que e") || inicio.equals("o que sao") || inicio.equals("o que significa")) return false;
        List<String> conteudo = palavrasDeConteudo(pergunta);
        return !conteudo.isEmpty() && SEGUE_GENERICAS.containsAll(conteudo);
    }

    public static boolean segueConversa(String pergunta) {
        List<String> ws = new ArrayList<>();
        for (String w : separar(normalizar(pergunta))) {
            String limpa = tirarPontas(w, NOME_PONTAS);
            if (!limpa.isEmpty()) ws.add(limpa);
        }
        if (ws.isEmpty()) return false;
        if (SEGUE_INICIOS.contains(ws.get(0)) && !(ws.size() > 1 && ws.get(1).equals("ai"))) return true;
        for (String w : ws) if (SEGUE_PALAVRAS.contains(w)) return true;
        String junto = " " + String.join(" ", ws) + " ";
        for (String f : SEGUE_FRASES) if (junto.contains(" " + f + " ")) return true;
        if (seguimentoGenerico(pergunta)) return true;
        List<String> conteudo = palavrasDeConteudo(pergunta);
        if (ws.size() > 2 || !conteudo.isEmpty()) return false;
        for (String w : ws) if (!SOCIAIS.contains(w)) return true;
        return false;
    }

    /**
     * O que procurar no RAG, em ordem (rag_queries): o assunto do pedido ou a pergunta; depois, só o nome
     * próprio ("O que Santos Dumont inventou?", "sobre a cadela Laika").
     */
    public static List<String> consultasRag(String pergunta) {
        List<String> r = new ArrayList<>();
        String assunto = assuntoDoPedido(pergunta);
        String primeira = assunto != null ? assunto : pergunta;
        r.add(primeira);
        String nome = nomeDaPergunta(primeira);
        if (nome != null && !palavrasDeConteudo(nome).equals(palavrasDeConteudo(primeira))) r.add(nome);
        return r;
    }

    /** Quantos trechos do RAG cabem no prompt (rag_chunks): 1 com janela de 256, 2 com 512, 4 com 1024, 6 com 2048. */
    public static int trechosRag(int bloco) {
        return Math.min(6, Math.max(1, bloco / 256));
    }

    /** Uma troca no formato do chat (chat_turn). */
    public static String turno(String pergunta, String resposta) {
        return USER + " " + pergunta + " " + ASSISTANT + " " + resposta + " " + END;
    }

    /**
     * As palavras pessoais do texto (personal_words): sem o começo educado ("Você sabe...") e sem "laika"
     * quando o assunto é a cadela ("Quem foi a cadela Laika?").
     */
    public static Set<String> palavrasPessoais(String texto) {
        List<String> ws = palavras(EDUCADO.matcher(normalizar(texto)).replaceFirst(" "));
        Set<String> achadas = new LinkedHashSet<>();
        for (String w : ws) if (PERSONAL.contains(w)) achadas.add(w);
        if (achadas.contains("laika")) {
            for (String w : ws) {
                if (LAIKA_CADELA.contains(w)) {
                    achadas.remove("laika");
                    break;
                }
            }
        }
        return achadas;
    }

    /** Decide se vale procurar contexto nos textos (mesma regra do wants_rag). */
    /** Cumprimentos e despedidas não vão para o RAG (_SOCIAL_RAG do data_utils.py). */
    private static final Set<String> SOCIAIS_RAG = conjunto(
            "oi ola ei opa obrigado obrigada valeu tchau ate logo bom boa dia tarde noite tudo bem beleza ok certo legal "
            + "show otimo sim nao kkk kkkk haha blz "
            + "laika ate mais amanha adeus falou abraco abracos pra para voce tambem muito e ai ola");

    /** Só cumprimento, agradecimento ou despedida ("Bom dia!", "Tchau, Laika!"): social_message do data_utils.py. */
    public static boolean mensagemSocial(String pergunta) {
        List<String> ws = new ArrayList<>();
        for (String w : separar(normalizar(pergunta))) {
            String limpa = tirarPontas(w, NOME_PONTAS);
            if (!limpa.isEmpty()) ws.add(limpa);
        }
        return !ws.isEmpty() && ws.size() <= 6 && SOCIAIS_RAG.containsAll(ws);
    }

    private static final Pattern RESUMO = Pattern.compile("\\bresum|\\bideia principal|\\bpontos principais");

    /** Pedido de resumo de um texto que veio na mensagem (wants_summary): a geração evita copiar o texto. */
    public static boolean querResumo(String pergunta) {
        return separar(pergunta).length > 30 && RESUMO.matcher(normalizar(pergunta)).find();
    }

    private static final Pattern CONTA = Pattern.compile(
            "^(?:quanto (?:e|da|sao)|calcule|qual (?:e|eh) o resultado de|resolva)?\\s*"
            + "(-?\\d+(?:[.,]\\d+)?)\\s*(\\+|-|x|\\*|×|÷|/|:|mais|menos|vezes|dividido por)\\s*"
            + "(-?\\d+(?:[.,]\\d+)?)\\s*[?.!=]*$");

    private static String numero(java.math.BigDecimal d) {
        java.math.BigDecimal s = d.stripTrailingZeros();
        String t = s.scale() <= 0 ? s.toBigInteger().toString() : s.toPlainString();
        return t.replace('.', ',');
    }

    /** Resposta pronta de uma conta com dois números ("7 + 5 = 12."), ou null (direct_math do data_utils.py). */
    public static String contaDireta(String pergunta) {
        Matcher m = CONTA.matcher(String.join(" ", separar(normalizar(pergunta))));
        if (!m.matches()) return null;
        java.math.BigDecimal a = new java.math.BigDecimal(m.group(1).replace(',', '.'));
        java.math.BigDecimal b = new java.math.BigDecimal(m.group(3).replace(',', '.'));
        String o = m.group(2);
        String op = o.equals("+") || o.equals("mais") ? "+" : o.equals("-") || o.equals("menos") ? "-"
                : o.equals("x") || o.equals("*") || o.equals("×") || o.equals("vezes") ? "×" : "÷";
        java.math.BigDecimal r;
        if (op.equals("÷")) {
            if (b.signum() == 0) return "Não dá para dividir por zero.";
            r = a.divide(b, 4, java.math.RoundingMode.HALF_UP);
        } else {
            r = op.equals("+") ? a.add(b) : op.equals("-") ? a.subtract(b) : a.multiply(b);
        }
        if (r.abs().compareTo(java.math.BigDecimal.TEN.pow(15)) >= 0) return null;
        return numero(a) + " " + op + " " + numero(b) + " = " + numero(r) + ".";
    }

    private static final Pattern PERGUNTA_DE_FATO = Pattern.compile(
            "^(?:o que (?:e|sao|significa)|quem (?:e|foi|sao|foram)|qual (?:e|foi)|onde|quando|quant[oa]s?)\\b");

    /** Pergunta sobre o que a própria Laika acabou de dizer: não vai para o RAG. Igual ao about_previous do Python. */
    public static boolean sobreAResposta(String pergunta, String anterior) {
        if (anterior == null || anterior.isEmpty() || separar(pergunta).length > 8 || nomeDaPergunta(pergunta) != null) {
            return false;
        }
        if (PERGUNTA_DE_FATO.matcher(String.join(" ", palavras(pergunta))).find()) return false;
        List<String> ws = palavrasDeConteudo(pergunta);
        Set<String> ditas = new HashSet<>();
        for (String w : palavrasDeConteudo(anterior)) ditas.add(IndiceRag.radical(w));
        if (ws.isEmpty() || ws.size() > 2) return false;
        for (String w : ws) if (!ditas.contains(IndiceRag.radical(w))) return false;
        return true;
    }

    public static boolean querRag(String pergunta) {
        return querRag(pergunta, null);
    }

    // Conversa e pedidos de criação ou de ajuste não vão para a busca (como o wants_rag do data_utils.py).
    private static final Pattern CRIACAO = Pattern.compile(
            "\\b(?:um|uma|outro|outra) (?:historia|historinha|conto|fabula|poema|poesia|piada|rima|letra)\\b");
    private static final Set<String> VERBOS_CRIAR = conjunto("conte conta contar escreva escreve escrever invente "
            + "inventa inventar crie cria criar faca faz fazer componha");
    private static final Set<String> AJUSTE = conjunto("deixe deixa mude troque coloque tire aumente diminua encurte "
            + "reescreva refaca");
    private static final Set<String> PODE_AJUSTAR = conjunto("encurtar mudar repetir continuar aumentar reescrever "
            + "trocar tirar melhorar");
    private static final Set<String> PRIMEIRA_PESSOA = conjunto("estou to tou sinto sou tenho vou quero queria gosto "
            + "adoro amo odeio acho preciso fiquei fui acordei estava tava");
    private static final Set<String> PERGUNTANDO = conjunto("saber sobre que quem qual quais onde quando como quanto "
            + "quantos quantas");

    public static boolean querRag(String pergunta, String anterior) {
        String[] todas = separar(pergunta);
        if (pergunta.contains("Contexto:") || todas.length > 40 || mensagemSocial(pergunta)) return false;
        List<String> ws = new ArrayList<>();
        for (String p : todas) {
            String w = tirarPontas(normalizar(p), ",.!?:;\"'()");
            if (!w.isEmpty()) ws.add(w);
        }
        // "Conte uma história sobre um dragão" (mas "Me conte a história do Brasil" busca)
        if (CRIACAO.matcher(String.join(" ", ws)).find() && ws.stream().anyMatch(VERBOS_CRIAR::contains)) return false;
        String assunto = assuntoDoPedido(pergunta);
        if (assunto != null) return palavrasPessoais(assunto).isEmpty();
        if (sobreAResposta(pergunta, anterior)) return false;
        if (ws.stream().noneMatch(PERGUNTANDO::contains)) {
            List<String> inicio = new ArrayList<>(ws);
            inicio.removeIf(w -> w.equals("agora") || w.equals("mas") || w.equals("e") || w.equals("entao"));
            // "Agora deixe o final mais feliz", "Pode encurtar?"
            if (!inicio.isEmpty() && (AJUSTE.contains(inicio.get(0))
                    || (inicio.get(0).equals("pode") || inicio.get(0).equals("poderia"))
                    && inicio.subList(1, Math.min(3, inicio.size())).stream().anyMatch(PODE_AJUSTAR::contains))) {
                return false;
            }
            // "Estou triste hoje", "Tenho um cachorro"
            if (ws.subList(0, Math.min(3, ws.size())).stream().anyMatch(PRIMEIRA_PESSOA::contains)) return false;
        }
        List<String> primeiras = new ArrayList<>();
        for (int i = 0; i < Math.min(2, todas.length); i++) {
            primeiras.add(tirarPontas(todas[i].toLowerCase(Locale.ROOT), ",.!?:;"));
        }
        if (!primeiras.isEmpty() && primeiras.get(0).equals("me")) primeiras.remove(0);
        if (!primeiras.isEmpty() && (primeiras.get(0).equals("dê") || INSTRUCTIONS.contains(normalizar(primeiras.get(0))))) {
            return false;
        }
        if (!palavrasPessoais(pergunta).isEmpty() || seguimentoGenerico(pergunta)) return false;
        return !palavrasDeConteudo(pergunta).isEmpty();
    }

    public static String perguntaComContexto(String pergunta, String contexto) {
        return "Contexto: " + contexto + "\nPergunta: " + pergunta;
    }

    /**
     * Corta o contexto (em palavras) até a pergunta com contexto caber em `orcamento` tokens.
     * Devolve o texto da pergunta com contexto, ou null se nem um contexto curto couber.
     */
    public static String ajustarContexto(ToIntFunction<String> contarTokens, String pergunta, String contexto,
                                         int orcamento) {
        return ajustarContexto(contarTokens, pergunta, contexto, orcamento, MAX_CONTEXT_WORDS);
    }

    /** Igual, com outro limite de palavras (MAX_CONTEXT_WORDS por trecho, quando há vários). */
    public static String ajustarContexto(ToIntFunction<String> contarTokens, String pergunta, String contexto,
                                         int orcamento, int maxPalavras) {
        String[] palavras = separar(contexto);
        int n = Math.min(palavras.length, maxPalavras);
        while (n >= 12) {
            String trecho = String.join(" ", Arrays.asList(palavras).subList(0, n)) + (n < palavras.length ? "..." : "");
            String texto = perguntaComContexto(pergunta, trecho);
            if (contarTokens.applyAsInt(texto) <= orcamento) return texto;
            n -= 10;
        }
        return null;
    }
}
