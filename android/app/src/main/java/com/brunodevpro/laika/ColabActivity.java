package com.brunodevpro.laika;

import android.Manifest;
import android.provider.Settings;
import android.os.PowerManager;
import android.annotation.SuppressLint;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.ComponentActivity;
import androidx.activity.EdgeToEdge;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.brunodevpro.laika.core.Json;
import com.brunodevpro.laika.core.colab.Caderno;
import com.brunodevpro.laika.core.colab.GitHub;

import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Liga as células do colab.ipynb pelo celular. O app dispara o workflow "Laika no Colab" do
 * repositório no GitHub, que liga uma máquina do Colab com o Colab CLI, roda as células com os
 * parâmetros escolhidos aqui e desliga a máquina no fim (não precisa deixar o Colab aberto).
 * O zip da célula 6 aparece em "Modelos prontos" e vira uma versão nova com um toque.
 */
public class ColabActivity extends ComponentActivity implements Motor.Ouvinte {
    // V6E1/V5E1: TPUs (o workflow liga com --tpu; o train.py e o finetune.py usam a TPU pelo TorchTPU).
    private static final String[] GPUS = {"T4", "L4", "G4", "A100", "H100", "V6E1", "V5E1", "nenhuma"};
    private static final String[] NOMES_GPU = {"T4", "L4", "G4", "A100", "H100",
            "TPU v6e-1 (~5 unidades/h; treino e fine-tuning)", "TPU v5e-1 (treino e fine-tuning)",
            "Sem GPU (só para baixar dados e exportar)"};
    private static final String URL_TOKEN = "https://github.com/settings/personal-access-tokens/new";

    private Motor motor;
    private PainelTarefa painel;
    private LinearLayout caixaConfig, caixaUnidades, caixaCelulas, caixaExecucoes, caixaModelos, caixaConta;
    private final ExecutorService rede = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());

    private List<Caderno.Celula> celulas;
    private final Set<Integer> marcadas = new TreeSet<>();
    private final Map<String, String> valores = new HashMap<>();
    private String gpu;
    /** O notebook da tela: o da Laika ou o da mini-LLM da HP 50g (cada um com as suas escolhas guardadas). */
    private String notebook = GitHub.CADERNO_LAIKA;
    private List<GitHub.Execucao> execucoes = new ArrayList<>();
    private Map<Long, GitHub.Verificacao> verificacoes = new HashMap<>();
    private List<GitHub.Artefato> artefatos = new ArrayList<>();
    private String erroRede;
    private boolean temWorkflow = true, buscando, visivel, consultandoUnidades;
    private long aberta = -1;
    private int rodadas;

    private final Runnable periodico = new Runnable() {
        @Override
        public void run() {
            if (!visivel) return;
            atualizar(false);
        }
    };

    /** Artefato esperando o usuário escolher onde salvar o zip. */
    private GitHub.Artefato salvarArtefato;
    private final ActivityResultLauncher<String> criarZip = registerForActivityResult(
            new ActivityResultContracts.CreateDocument("application/zip"), uri -> {
                if (uri != null && salvarArtefato != null) motor.salvarZipDoColab(Colab.github(this), salvarArtefato, uri);
                salvarArtefato = null;
            });

    private final ActivityResultLauncher<String> pedirNotificacoes = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), ok -> {
            });

    @Override
    protected void onCreate(Bundle salvo) {
        EdgeToEdge.enable(this);
        super.onCreate(salvo);
        setContentView(R.layout.activity_versoes);
        motor = Motor.get(this);
        ((TextView) findViewById(R.id.titulo)).setText(R.string.colab);
        findViewById(R.id.voltar).setOnClickListener(v -> finish());
        painel = new PainelTarefa(this, motor);
        LinearLayout conteudo = findViewById(R.id.conteudo);
        caixaConfig = caixa(conteudo);
        caixaUnidades = caixa(conteudo);
        caixaCelulas = caixa(conteudo);
        caixaExecucoes = caixa(conteudo);
        caixaModelos = caixa(conteudo);
        caixaConta = caixa(conteudo);

        View topo = findViewById(R.id.topo), rolagem = findViewById(R.id.rolagem);
        int topoPad = topo.getPaddingTop();
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.raiz), (v, insets) -> {
            Insets sys = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = insets.getInsets(WindowInsetsCompat.Type.ime());
            v.setPadding(sys.left, 0, sys.right, 0);
            topo.setPadding(topo.getPaddingLeft(), topoPad + sys.top, topo.getPaddingRight(), topo.getPaddingBottom());
            rolagem.setPadding(0, 0, 0, Math.max(sys.bottom, ime.bottom));
            return WindowInsetsCompat.CONSUMED;
        });

        notebook = Colab.prefs(this).getString("notebook", GitHub.CADERNO_LAIKA);
        carregarEscolhas();
    }

    private boolean hp50g() {
        return GitHub.CADERNO_HP50G.equals(notebook);
    }

    /** As chaves das escolhas guardadas: as da Laika sem sufixo (como antes), as da HP 50g com "_hp50g". */
    private String chave(String k) {
        return hp50g() ? k + "_hp50g" : k;
    }

    /** Escolhas guardadas da última vez (do notebook atual). */
    private void carregarEscolhas() {
        android.content.SharedPreferences p = Colab.prefs(this);
        marcadas.clear();
        valores.clear();
        gpu = p.getString(chave("gpu"), hp50g() ? "L4" : "T4");
        for (String s : p.getString(chave("marcadas"), hp50g() ? "2" : "4,6").split(",")) {
            if (!s.isEmpty()) marcadas.add(Integer.parseInt(s));
        }
        try {
            @SuppressWarnings("unchecked")
            Map<String, Object> v = (Map<String, Object>) Json.ler(p.getString(chave("valores"), "{}"));
            for (Map.Entry<String, Object> e : v.entrySet()) valores.put(e.getKey(), String.valueOf(e.getValue()));
        } catch (RuntimeException ignorado) {
            // sem valores guardados
        }
        celulas = null;
        String cache = p.getString(chave("caderno"), null);
        if (cache != null) {
            try {
                celulas = Caderno.ler(cache);
            } catch (RuntimeException ignorado) {
                celulas = null;
            }
        }
    }

    /** Troca entre o notebook da Laika e o da HP 50g. */
    private void trocarNotebook(String nb) {
        if (nb.equals(notebook)) return;
        guardarEscolhas();
        notebook = nb;
        Colab.prefs(this).edit().putString("notebook", nb).apply();
        carregarEscolhas();
        montarCelulas();
        atualizar(true);
    }

    private LinearLayout caixa(LinearLayout pai) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        pai.addView(l, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));
        return l;
    }

    @Override
    protected void onStart() {
        super.onStart();
        visivel = true;
        motor.adicionarOuvinte(this);
        painel.atualizar();
        montarTudo();
        Colab.acompanhar(this);
        if (Colab.configurado(this)) {
            atualizar(true);
            // O saldo muda devagar: consulta sozinho se a última consulta tem mais de 2 horas.
            android.content.SharedPreferences p = Colab.prefs(this);
            long ultima = Math.max(p.getLong("unidades_quando", 0), p.getLong("unidades_tentativa", 0));
            if (System.currentTimeMillis() - ultima > 2 * 3600_000L) {
                consultarUnidades();
            }
        }
    }

    @Override
    protected void onStop() {
        visivel = false;
        ui.removeCallbacks(periodico);
        motor.removerOuvinte(this);
        guardarEscolhas();
        Colab.acompanhar(this);
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        rede.shutdownNow();
        super.onDestroy();
    }

    private void guardarEscolhas() {
        StringBuilder m = new StringBuilder();
        for (int n : marcadas) m.append(m.length() > 0 ? "," : "").append(n);
        Colab.prefs(this).edit().putString(chave("gpu"), gpu).putString(chave("marcadas"), m.toString())
                .putString(chave("valores"), Json.escrever(new LinkedHashMap<String, Object>(valores))).apply();
    }

    @Override
    public void estadoMudou() {
        painel.atualizar();
    }

    @Override
    public void backupNovo(String titulo, String texto, String id) {
        SeletorModelos.mostrarBackupNovo(this, motor, titulo, texto, id);
    }

    @Override
    public void aviso(String titulo, String texto) {
        if (titulo == null) Toast.makeText(this, texto, Toast.LENGTH_LONG).show();
        else new AlertDialog.Builder(this).setTitle(titulo).setMessage(texto).setPositiveButton("OK", null).show();
    }

    // ---------- rede ----------

    /** Busca no GitHub o que a tela mostra. tudo: também o notebook (as células). */
    private void atualizar(boolean tudo) {
        if (buscando || !Colab.configurado(this)) return;
        buscando = true;
        ui.removeCallbacks(periodico);
        boolean comArtefatos = tudo || rodadas++ % 4 == 0;
        long abertaAgora = aberta;
        String nb = notebook;
        rede.execute(() -> {
            GitHub g = Colab.github(this);
            String erro = null, caderno = null, ramo = null;
            Boolean wf = null;
            List<GitHub.Execucao> ex = null;
            Map<Long, GitHub.Verificacao> vers = new HashMap<>();
            List<GitHub.Artefato> arts = null;
            try {
                if (tudo || celulas == null) {
                    ramo = g.ramoPrincipal();
                    wf = g.temWorkflow();
                    caderno = g.caderno(ramo, nb);
                }
                ex = g.execucoes(8);
                for (GitHub.Execucao e : ex) {
                    if (!e.terminou() || e.id == abertaAgora) {
                        try {
                            GitHub.Verificacao v = g.verificacao(e);
                            if (v != null) vers.put(e.id, v);
                        } catch (IOException semDetalhes) {
                            // a execução aparece sem os detalhes ao vivo
                        }
                    }
                }
                if (comArtefatos) arts = g.artefatos();
            } catch (IOException | RuntimeException e) {
                erro = e.getMessage() == null ? e.toString() : e.getMessage();
            }
            String fErro = erro, fCaderno = caderno, fRamo = ramo;
            Boolean fWf = wf;
            List<GitHub.Execucao> fEx = ex;
            List<GitHub.Artefato> fArts = arts;
            ui.post(() -> {
                buscando = false;
                if (isDestroyed()) return;
                erroRede = fErro;
                if (fRamo != null) Colab.prefs(this).edit().putString("ramo", fRamo).apply();
                if (fWf != null) temWorkflow = fWf;
                if (fCaderno != null && nb.equals(notebook)) {  // ignora a resposta de um notebook já trocado
                    try {
                        celulas = Caderno.ler(fCaderno);
                        Colab.prefs(this).edit().putString(chave("caderno"), fCaderno).apply();
                    } catch (RuntimeException e) {
                        erroRede = "o colab.ipynb do repositório não abriu: " + e.getMessage();
                    }
                    montarCelulas();
                }
                if (fEx != null) {
                    execucoes = fEx;
                    verificacoes = vers;
                }
                if (fArts != null) artefatos = fArts;
                montarConfig();
                montarExecucoes();
                montarModelos();
                boolean ativa = false;
                for (GitHub.Execucao e : execucoes) ativa |= !e.terminou();
                if (visivel) ui.postDelayed(periodico, ativa ? 10_000 : 60_000);
            });
        });
    }

    // ---------- montagem da tela ----------

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private TextView texto(String s, float tamanho, int cor, boolean negrito) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(tamanho);
        t.setTextColor(getColor(cor));
        if (negrito) t.setTypeface(t.getTypeface(), Typeface.BOLD);
        return t;
    }

    private void secao(LinearLayout pai, String titulo) {
        TextView t = texto(titulo, 12, R.color.topo_sub, true);
        t.setLetterSpacing(0.08f);
        t.setPadding(dp(4), dp(18), dp(4), dp(8));
        pai.addView(t);
    }

    private LinearLayout cartao(LinearLayout pai) {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackgroundResource(R.drawable.cartao);
        c.setPadding(dp(16), dp(14), dp(16), dp(12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(10);
        pai.addView(c, lp);
        return c;
    }

    private LinearLayout linha(LinearLayout pai) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.HORIZONTAL);
        pai.addView(l);
        return l;
    }

    private TextView botao(LinearLayout linha, String rotulo, boolean primario, View.OnClickListener acao) {
        TextView b = texto(rotulo, 14, primario ? R.color.texto_usuario : R.color.chip_texto, true);
        b.setBackgroundResource(primario ? R.drawable.botao_primario : R.drawable.botao_secundario);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(14), dp(8), dp(14), dp(8));
        b.setOnClickListener(acao);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.rightMargin = dp(8);
        lp.topMargin = dp(8);
        linha.addView(b, lp);
        return b;
    }

    private static void ligado(View v, boolean ligado) {
        v.setEnabled(ligado);
        v.setAlpha(ligado ? 1f : 0.45f);
    }

    private void abrirLink(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (RuntimeException e) {
            Toast.makeText(this, "Nenhum navegador para abrir " + url, Toast.LENGTH_LONG).show();
        }
    }

    private void montarTudo() {
        montarConfig();
        montarUnidades();
        montarCelulas();
        montarExecucoes();
        montarModelos();
        montarConta();
    }

    // --- configuração ---

    private void montarConfig() {
        caixaConfig.removeAllViews();
        if (!Colab.configurado(this)) {
            secao(caixaConfig, "LIGAR AO COLAB");
            LinearLayout c = cartao(caixaConfig);
            c.addView(texto("Treinar na nuvem sem deixar o Colab aberto", 16, R.color.topo_texto, true));
            TextView t = texto("O app pede ao GitHub Actions do seu repositório para ligar uma máquina do Colab "
                    + "(com o Colab CLI), rodar as células que você escolher e desligar no fim. Você pode fechar o "
                    + "app: ele avisa quando terminar.\n\nUma vez só:\n"
                    + "1. No GitHub, junte o branch do app ao main (o arquivo .github/workflows/colab.yml precisa "
                    + "estar no branch principal).\n"
                    + "2. Crie um token \"fine-grained\" só para o repositório LLM_Laika, com as permissões "
                    + "Actions (leitura e escrita), Secrets (leitura e escrita) e Contents (leitura).\n"
                    + "3. No Colab (navegador), rode a célula 0 do colab.ipynb: ela autoriza o Colab CLI com a sua "
                    + "conta Google e guarda essa permissão no GitHub.\n"
                    + "4. Cole aqui o repositório e o token.", 13, R.color.texto_laika, false);
            t.setPadding(0, dp(6), 0, dp(4));
            c.addView(t);
            EditText repo = campo(c, "Repositório (dono/nome)", Colab.repo(this), false);
            EditText token = campo(c, "Token do GitHub", "", true);
            LinearLayout l = linha(c);
            botao(l, "Conectar", true, v -> conectar(repo.getText().toString(), token.getText().toString()));
            botao(l, "Criar token", false, v -> abrirLink(URL_TOKEN));
            LinearLayout l2 = linha(c);
            botao(l2, "Abrir o colab.ipynb no Colab", false, v -> abrirLink(urlColab()));
            return;
        }
        if (erroRede != null || !temWorkflow) {
            LinearLayout c = cartao(caixaConfig);
            String msg = !temWorkflow ? "O workflow do Colab (.github/workflows/colab.yml) ainda não está no branch "
                    + "principal do repositório. No GitHub, junte o branch do app ao main e toque em Tentar de novo."
                    : "Não consegui falar com o GitHub: " + erroRede;
            c.addView(texto(msg, 14, R.color.perigo, false));
            LinearLayout l = linha(c);
            botao(l, "Tentar de novo", true, v -> atualizar(true));
            botao(l, "Trocar o token", false, v -> trocarToken());
        }
    }

    private String urlColab() {
        return "https://colab.research.google.com/github/" + Colab.repo(this) + "/blob/" + Colab.ramo(this) + "/" + notebook;
    }

    private EditText campo(LinearLayout pai, String dica, String valor, boolean senha) {
        EditText e = new EditText(this);
        e.setHint(dica);
        e.setText(valor);
        e.setTextSize(15);
        e.setSingleLine(true);
        e.setInputType(senha ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD
                : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        pai.addView(e, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));
        return e;
    }

    private void conectar(String repo, String token) {
        repo = repo.trim().replaceFirst("^https?://github\\.com/", "").replaceAll("/+$", "");
        if (!repo.matches("[\\w.-]+/[\\w.-]+") || token.trim().length() < 20) {
            Toast.makeText(this, "Confira o repositório (dono/nome) e o token.", Toast.LENGTH_LONG).show();
            return;
        }
        try {
            Colab.salvar(this, repo, token);
        } catch (IOException e) {
            Toast.makeText(this, "Não consegui guardar o token: " + e.getMessage(), Toast.LENGTH_LONG).show();
            return;
        }
        celulas = null;
        montarTudo();
        atualizar(true);
    }

    private void trocarToken() {
        new AlertDialog.Builder(this).setTitle("Trocar o token?")
                .setMessage("O token guardado no celular é apagado e você cola outro (o repositório pode mudar também).")
                .setPositiveButton("Trocar", (d, w) -> {
                    Colab.esquecerToken(this);
                    montarTudo();
                })
                .setNegativeButton("Cancelar", null).show();
    }

    // --- células ---

    private void montarCelulas() {
        caixaCelulas.removeAllViews();
        if (!Colab.configurado(this)) return;
        secao(caixaCelulas, "RODAR CÉLULAS NO COLAB");
        // Qual notebook: o da Laika (colab.ipynb) ou o da mini-LLM da HP 50g (hp50g/hp50g.ipynb).
        LinearLayout proj = linha(caixaCelulas);
        proj.setPadding(dp(2), 0, 0, dp(8));
        botao(proj, "Laika", !hp50g(), v -> trocarNotebook(GitHub.CADERNO_LAIKA));
        botao(proj, "HP 50g", hp50g(), v -> trocarNotebook(GitHub.CADERNO_HP50G));
        if (celulas == null) {
            TextView t = texto(erroRede == null ? "Lendo as células do " + notebook + "…" : "As células aparecem quando o "
                    + "app conseguir ler o " + notebook + " do repositório.", 14, R.color.aviso, false);
            t.setPadding(dp(4), 0, dp(4), 0);
            caixaCelulas.addView(t);
            return;
        }
        LinearLayout atalhos = cartao(caixaCelulas);
        atalhos.addView(texto("Atalhos", 13, R.color.topo_sub, true));
        if (hp50g()) {
            montarAtalhosHp(atalhos);
            for (Caderno.Celula c : celulas) montarCelula(c);
            LinearLayout fim = linha(caixaCelulas);
            TextView rodar = botao(fim, "Rodar no Colab", true, v -> confirmarRodar());
            rodar.setPadding(dp(22), dp(11), dp(22), dp(11));
            return;
        }
        LinearLayout a1 = linha(atalhos), a2 = linha(atalhos), a3 = linha(atalhos), a4 = linha(atalhos),
                a5 = linha(atalhos), a6 = linha(atalhos), a7 = linha(atalhos);
        botao(a1, "Só fine-tuning", false, v -> marcar(4, 6));
        botao(a1, "Tudo do zero", false, v -> {
            valores.put("3.MODO", "do_zero");
            marcar(2, 3, 4, 6);
        });
        botao(a2, "Atualizar dados", false, v -> marcar(2));
        botao(a2, "Só exportar", false, v -> marcar(6));
        // Baixar 1 milhão de artigos não precisa de GPU (economiza unidades); o treino vem depois.
        botao(a3, "1 milhão de artigos", false, v -> {
            valores.put("2.ARTIGOS", "1 milhão");
            gpu = "nenhuma";
            marcar(2);
        });
        // ~52M de parâmetros: tokenizer e modelo novos (do_zero), melhor na A100.
        botao(a3, "Modelo de 50M", false, v -> {
            valores.put("3.MODO", "do_zero");
            valores.put("3.PRESET", "colab_50m");
            gpu = "A100";
            marcar(3, 4, 6);
        });
        // 100M (contexto 2048, RoPE): primeiro os dados (Wikipédia inteira, Carolina, GigaVerbo; sem GPU),
        // depois o treino na A100 e a avaliação (célula 7). Se parar no limite de 6 h, rode "Modelo de 100M" de novo
        // com MODO "continuar". Os dados incluem 300 mil conversas do GigaVerbo-v2-SFT para o fine-tuning.
        botao(a4, "Dados para 100M", false, v -> {
            valores.put("2.ARTIGOS", "todos (~1,1 milhão)");
            valores.put("2.CAROLINA", "tudo");
            valores.put("2.GIGAVERBO", "1,5 bilhão de tokens");
            valores.put("2.SFT", "300 mil conversas");
            gpu = "nenhuma";
            marcar(2);
        });
        botao(a4, "Modelo de 100M", false, v -> {
            valores.put("3.MODO", "do_zero");
            valores.put("3.PRESET", "colab_100m");
            valores.put("4.PERGUNTAS_WIKIPEDIA", "40000");
            gpu = "A100";
            marcar(3, 4, 6, 7);
        });
        // Mais tokens no 100M já treinado: mais GigaVerbo (sem GPU) e o pré-treino continuado (A100).
        botao(a5, "Estender o 100M", false, v -> estenderCem());
        // 30M especialista em conversa (docs/TREINO_30M.md): as conversas para o pré-treino (sem GPU) e o treino num
        // PROJETO próprio, para não mexer nos modelos de 100M e 200M.
        botao(a6, "Dados para 30M", false, v -> {
            valores.put("2.CONVERSAS_PRETREINO", "true");
            gpu = "nenhuma";
            marcar(2);
            Toast.makeText(this, "Célula 2 pronta, sem GPU: junta as conversas para o pré-treino do 30M.",
                    Toast.LENGTH_LONG).show();
        });
        botao(a6, "Modelo de 30M", false, v -> modeloTrinta(false));
        // Linha própria: com três botões, o terceiro não cabia e era espremido numa coluna fina (0.18.0).
        botao(a7, "Continuar o 30M", false, v -> modeloTrinta(true));
        TextView g = texto(rotuloGpu(gpu) + "  ▾", 15, R.color.topo_texto, true);
        g.setPadding(0, dp(12), 0, dp(4));
        g.setOnClickListener(v -> escolherGpu());
        atalhos.addView(g);

        for (Caderno.Celula c : celulas) montarCelula(c);

        LinearLayout fim = linha(caixaCelulas);
        TextView rodar = botao(fim, "Rodar no Colab", true, v -> confirmarRodar());
        rodar.setPadding(dp(22), dp(11), dp(22), dp(11));
    }

    /** Projeto (pastas próprias no Drive) do modelo de 30M: não apaga nem mistura os checkpoints do 100M e do 200M. */
    static final String PROJETO_30M = "laika30m";

    /**
     * Modelo de 30M especialista em conversa: pré-treino do zero (ou "continuar", se parou no limite de 6 h), o
     * fine-tuning com foco em conversa (sem conhecimento sem Contexto, menos leitura da Wikipédia e 200 mil do SFT),
     * exportar e avaliar, tudo na A100 e no PROJETO laika30m.
     */
    private void modeloTrinta(boolean continuar) {
        // Um PROJETO que o usuário já escolheu para o 30M (com "30" no nome) fica; qualquer outro vira laika30m, para
        // nunca treinar do zero por cima da pasta do 100M ou do 200M.
        String atual = valores.get("1.PROJETO") == null ? "" : valores.get("1.PROJETO").trim();
        final String projeto = atual.contains("30") ? atual : PROJETO_30M;
        String partir = valores.get("1.PARTIR_DE") == null ? "" : valores.get("1.PARTIR_DE").trim();
        String msg = (continuar
                ? "Continua o pré-treino do 30M do último passo salvo e, quando ele terminar, faz o fine-tuning, a "
                + "exportação e a avaliação.\n\n"
                : "Treina o 30M do zero (tokenizer novo de 16 mil, ~6,3 bilhões de tokens, com as conversas da célula 2 "
                + "no pré-treino), depois o fine-tuning de conversa, a exportação e a avaliação.\n\n"
                + "Antes, rode uma vez \"Dados para 30M\" (sem GPU).\n\n")
                + "PROJETO: " + projeto + " (pastas próprias no Drive; o 100M e o 200M não mudam)."
                + (partir.isEmpty() ? "" : " PARTIR_DE (\"" + partir + "\") fica vazio: o 30M não parte de outro modelo.")
                + " Na A100, a estimativa "
                + "é de ~4 a 9 h e ~20 a 45 unidades (não medido). Se parar no limite de ~5,5 h, toque em \"Continuar o "
                + "30M\": ele retoma do último passo salvo.\n\nDepois, para voltar aos outros modelos, apague o PROJETO "
                + "na célula 1.";
        new AlertDialog.Builder(this).setTitle(continuar ? "Continuar o 30M" : "Modelo de 30M (conversa)")
                .setMessage(msg)
                .setPositiveButton("Preparar", (d, w) -> {
                    valores.put("1.PROJETO", projeto);
                    String nome = valores.get("1.NOME");
                    if (nome == null || nome.trim().isEmpty()) valores.put("1.NOME", projeto.equals(PROJETO_30M)
                            ? "Laika 30M conversa" : projeto);
                    valores.put("1.PARTIR_DE", "");
                    valores.put("3.MODO", continuar ? "continuar" : "do_zero");
                    valores.put("3.PRESET", "colab_30m");
                    valores.put("3.PASSOS", "0");
                    valores.put("3.COMPILAR", "true");
                    valores.put("4.EPOCAS", "2");
                    valores.put("4.CONHECIMENTO", "nenhum");
                    valores.put("4.PERGUNTAS_WIKIPEDIA", "20000");
                    valores.put("4.SFT_MAXIMO", "200 mil");
                    gpu = "A100";
                    marcar(3, 4, 6, 7);
                    Toast.makeText(this, "Células 3, 4, 6 e 7 prontas (A100). Confira e toque em Rodar no Colab.",
                            Toast.LENGTH_LONG).show();
                })
                .setNegativeButton("Cancelar", null).show();
    }

    /** Tokens do GigaVerbo que o "Dados para 100M" baixa; a extensão treina com o que passar disso. */
    private static final double GIGAVERBO_BASE = 1.5e9, TOKENS_POR_PASSO = 16 * 8 * 2048;
    private static final String[] GIGAVERBO_TOTAL = {"4 bilhões de tokens", "6 bilhões de tokens",
            "8 bilhões de tokens", "10 bilhões de tokens"};

    /**
     * Estender o pré-treino do 100M com mais GigaVerbo: escolhe o total, mostra a conta (passos, horas, unidades)
     * e prepara os dois passos: baixar os dados sem GPU (célula 2) e treinar na A100 (célula 3, "continuar").
     */
    private void estenderCem() {
        String[] rotulos = new String[GIGAVERBO_TOTAL.length];
        for (int i = 0; i < rotulos.length; i++) {
            double bi = Double.parseDouble(GIGAVERBO_TOTAL[i].split(" ")[0]);
            rotulos[i] = String.format(Locale.getDefault(), "GigaVerbo com %.0f bilhões (+%.1f bilhões novos)", bi,
                    bi - GIGAVERBO_BASE / 1e9);
        }
        new AlertDialog.Builder(this).setTitle("Estender o 100M")
                .setItems(rotulos, (d, i) -> confirmarExtensao(GIGAVERBO_TOTAL[i])).show();
    }

    private void confirmarExtensao(String total) {
        double novos = Double.parseDouble(total.split(" ")[0]) * 1e9 - GIGAVERBO_BASE;
        long passos = Math.round(novos / TOKENS_POR_PASSO / 100) * 100;
        // ~2–2,5 h de A100 por bilhão de tokens (estimativa do docs/TREINO_100M.md); a A100 gasta ~5,4–7,5 unidades
        // por hora; mais ~1 h na primeira execução para calcular os tokens de novo.
        double horasMin = novos / 1e9 * 2 + 1, horasMax = novos / 1e9 * 2.5 + 1;
        float saldo = Colab.prefs(this).getFloat("unidades_saldo", Float.NaN);
        String msg = String.format(Locale.getDefault(),
                "Passo 1, sem GPU: baixa o que falta do GigaVerbo (%s no total; ~%.0f GB a mais no Drive).\n\n"
                        + "Passo 2, na A100: continua o pré-treino do 100M que já terminou, com %,d passos (~%.1f "
                        + "bilhões de tokens), taxa de aprendizado menor e os passos guardados no Drive.\n\n"
                        + "Estimativa: %.0f–%.0f h de A100 (%.0f–%.0f unidades), em %d a %d execuções de ~5,5 h. "
                        + "Quando uma parar no limite, toque em Estender → passo 2 de novo: continua do último "
                        + "passo salvo. No fim, rode \"Só fine-tuning\" e a célula 7 (avaliar).%s",
                total, novos / 1e9 * 4, passos, passos * TOKENS_POR_PASSO / 1e9, horasMin, horasMax,
                horasMin * 5.4, horasMax * 7.5, (int) Math.ceil(horasMin / 5.5), (int) Math.ceil(horasMax / 5.5),
                Float.isNaN(saldo) ? "" : String.format(Locale.getDefault(), "\n\nSaldo atual: %.1f unidades.", saldo));
        new AlertDialog.Builder(this).setTitle("Estender o 100M")
                .setMessage(msg)
                .setPositiveButton("Passo 2: treinar", (d, w) -> {
                    valores.put("2.GIGAVERBO", total);
                    valores.put("3.MODO", "continuar");
                    valores.put("3.PRESET", "colab_100m");
                    valores.put("3.PASSOS", String.valueOf(passos));
                    valores.put("3.COMPILAR", "true");
                    gpu = "A100";
                    marcar(3);
                    Toast.makeText(this, "Célula 3 pronta (A100). Confira e toque em Rodar no Colab.",
                            Toast.LENGTH_LONG).show();
                })
                .setNeutralButton("Passo 1: dados", (d, w) -> {
                    valores.put("2.GIGAVERBO", total);
                    gpu = "nenhuma";
                    marcar(2);
                    Toast.makeText(this, "Célula 2 pronta, sem GPU. Confira e toque em Rodar no Colab.",
                            Toast.LENGTH_LONG).show();
                })
                .setNegativeButton("Cancelar", null).show();
    }

    /**
     * Atalhos da Laika MoE para a HP 50g (hp50g/hp50g.ipynb), na ordem: dados sem GPU, varredura da taxa, denso de
     * comparação e treino final na A100, exportar sem GPU (hplm.bin v2, vetores de teste e a comparação).
     */
    private void montarAtalhosHp(LinearLayout atalhos) {
        LinearLayout a1 = linha(atalhos), a2 = linha(atalhos), a3 = linha(atalhos);
        botao(a1, "1. Dados do MoE (sem GPU)", false, v -> {
            gpu = "nenhuma";
            marcar(2);
        });
        botao(a1, "2. Varredura (A100)", false, v -> {
            gpu = "A100";
            marcar(3);
        });
        botao(a2, "3. Denso de comparação (A100)", false, v -> {
            gpu = "A100";
            marcar(4);
        });
        botao(a2, "4. Treino do MoE (A100)", false, v -> {
            gpu = "A100";
            marcar(6);
        });
        botao(a3, "5. Exportar (sem GPU)", false, v -> {
            gpu = "nenhuma";
            marcar(7);
        });
        TextView dica = texto("Os resultados ficam no Drive, em LLM_Laika/hp50g (export/MoE_final). Se um treino parar no "
                + "limite de ~6 h, rode o mesmo atalho de novo: continua de onde parou. A célula 1 sempre roda antes.", 12,
                R.color.aviso, false);
        dica.setPadding(0, dp(6), 0, 0);
        atalhos.addView(dica);
        TextView g = texto(rotuloGpu(gpu) + "  ▾", 15, R.color.topo_texto, true);
        g.setPadding(0, dp(12), 0, dp(4));
        g.setOnClickListener(v -> escolherGpu());
        atalhos.addView(g);
    }

    private void marcar(Integer... ns) {
        marcadas.clear();
        for (int n : ns) marcadas.add(n);
        montarCelulas();
        guardarEscolhas();
    }

    private static String nomeGpu(String g) {
        if ("V6E1".equals(g)) return "TPU v6e-1";
        if ("V5E1".equals(g)) return "TPU v5e-1";
        for (int i = 0; i < GPUS.length; i++) if (GPUS[i].equals(g)) return NOMES_GPU[i];
        return g;
    }

    /** "GPU: A100" ou "TPU v6e-1". */
    private static String rotuloGpu(String g) {
        return (g != null && g.startsWith("V") ? "" : "GPU: ") + nomeGpu(g);
    }

    private void escolherGpu() {
        int atual = 0;
        for (int i = 0; i < GPUS.length; i++) if (GPUS[i].equals(gpu)) atual = i;
        new AlertDialog.Builder(this).setTitle("GPU ou TPU do Colab")
                .setSingleChoiceItems(NOMES_GPU, atual, (d, i) -> {
                    gpu = GPUS[i];
                    d.dismiss();
                    montarCelulas();
                    guardarEscolhas();
                }).show();
    }

    private void montarCelula(Caderno.Celula c) {
        LinearLayout k = cartao(caixaCelulas);
        boolean sempre = c.numero == 1;
        CheckBox cb = new CheckBox(this);
        cb.setText(c.numero + ") " + c.nome);
        cb.setTextSize(16);
        cb.setTypeface(cb.getTypeface(), Typeface.BOLD);
        cb.setTextColor(getColor(R.color.topo_texto));
        cb.setChecked(sempre || marcadas.contains(c.numero));
        if (sempre || c.soNavegador) {  // não dá para desmarcar, mas segurar ainda mostra a explicação
            cb.setClickable(false);
            cb.setAlpha(0.45f);
        }
        k.addView(cb);
        // Sem textos embaixo das células: a explicação (os comentários da célula no notebook) abre ao segurar o nome.
        String explicacao = c.soNavegador ? "Só funciona no navegador, no Colab." : c.descricao;
        cb.setOnLongClickListener(v -> {
            new AlertDialog.Builder(this).setTitle(c.numero + ") " + c.nome)
                    .setMessage(explicacao == null || explicacao.isEmpty() ? c.titulo : explicacao)
                    .setPositiveButton("OK", null).show();
            return true;
        });
        if (c.soNavegador) return;
        LinearLayout params = new LinearLayout(this);
        params.setOrientation(LinearLayout.VERTICAL);
        params.setPadding(dp(32), 0, 0, 0);
        k.addView(params);
        // Da célula 1 só aparece o PROJETO: o RAMO vem do GitHub (o laika_colab.py usa o ramo do workflow).
        for (Caderno.Parametro p : c.parametros) if (!(sempre && p.nome.equals("RAMO"))) montarParametro(params, c, p);
        if (sempre) return;
        params.setVisibility(cb.isChecked() ? View.VISIBLE : View.GONE);
        cb.setOnCheckedChangeListener((v, marcada) -> {
            if (marcada) marcadas.add(c.numero);
            else marcadas.remove(c.numero);
            params.setVisibility(marcada ? View.VISIBLE : View.GONE);
            guardarEscolhas();
        });
    }

    /** O valor escolhido, ou o padrão do notebook se o guardado não vale mais (o parâmetro mudou de tipo). */
    private String valor(Caderno.Celula c, Caderno.Parametro p) {
        String chave = c.numero + "." + p.nome, v = valores.get(chave);
        if (v != null) {
            try {
                Caderno.converter(p, v);
                return v;
            } catch (IllegalArgumentException naoVale) {
                valores.remove(chave);
            }
        }
        return Caderno.textoDoPadrao(p);
    }

    private void montarParametro(LinearLayout pai, Caderno.Celula c, Caderno.Parametro p) {
        String chave = c.numero + "." + p.nome;
        if (p.tipo.equals("boolean")) {
            CheckBox b = new CheckBox(this);
            b.setText(p.nome);
            b.setTextSize(14);
            b.setTextColor(getColor(R.color.texto_laika));
            b.setChecked("true".equals(valor(c, p)));
            b.setOnCheckedChangeListener((v, x) -> valores.put(chave, x ? "true" : "false"));
            pai.addView(b);
            return;
        }
        if (p.passo > 0) {
            montarBarrinha(pai, chave, p, Double.parseDouble(valor(c, p)));
            return;
        }
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        TextView nome = texto(p.nome, 14, R.color.texto_laika, false);
        nome.setMinWidth(dp(96));
        l.addView(nome);
        if (p.tipo.equals("opcoes")) {
            TextView o = texto(valor(c, p) + "  ▾", 15, R.color.azul, true);
            o.setPadding(dp(8), dp(10), dp(8), dp(10));
            o.setOnClickListener(v -> {
                String[] ops = p.opcoes.toArray(new String[0]);
                int atual = Math.max(0, p.opcoes.indexOf(valor(c, p)));
                new AlertDialog.Builder(this).setTitle(p.nome).setSingleChoiceItems(ops, atual, (d, i) -> {
                    valores.put(chave, ops[i]);
                    o.setText(ops[i] + "  ▾");
                    d.dismiss();
                }).show();
            });
            l.addView(o);
        } else {
            EditText e = new EditText(this);
            e.setText(valor(c, p));
            e.setTextSize(15);
            e.setSingleLine(true);
            e.setMinWidth(dp(120));
            e.setInputType(p.tipo.equals("integer") ? InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_SIGNED
                    : p.tipo.equals("number") ? InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL
                    : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
            e.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a, int b, int d) {
                }

                public void onTextChanged(CharSequence s, int a, int b, int d) {
                }

                public void afterTextChanged(Editable s) {
                    valores.put(chave, s.toString());
                }
            });
            l.addView(e);
        }
        pai.addView(l);
    }

    /** Parâmetro "slider" do notebook: nome e valor em cima, a barrinha embaixo. */
    private void montarBarrinha(LinearLayout pai, String chave, Caderno.Parametro p, double atual) {
        TextView rotulo = texto(p.nome + ": " + numero(atual), 14, R.color.texto_laika, false);
        rotulo.setPadding(0, dp(8), 0, 0);
        pai.addView(rotulo);
        SeekBar b = new SeekBar(this);
        b.setMax((int) Math.round((p.maximo - p.minimo) / p.passo));
        b.setProgress((int) Math.round((atual - p.minimo) / p.passo));
        b.setPadding(dp(8), dp(8), dp(16), dp(8));
        b.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar s, int i, boolean doUsuario) {
                if (!doUsuario) return;
                double v = p.minimo + i * p.passo;
                valores.put(chave, numero(v));
                rotulo.setText(p.nome + ": " + numero(v));
            }

            public void onStartTrackingTouch(SeekBar s) {
            }

            public void onStopTrackingTouch(SeekBar s) {
                guardarEscolhas();
            }
        });
        pai.addView(b, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));
    }

    /** 200.0 -> "200", 2.5 -> "2.5" (o mesmo formato do Caderno.textoDoPadrao). */
    private static String numero(double v) {
        v = Math.round(v * 1000) / 1000.0;
        return v == Math.rint(v) ? String.valueOf((long) v) : String.valueOf(v);
    }

    // --- rodar ---

    private void confirmarRodar() {
        if (celulas == null) return;
        Map<String, Object> params = new LinkedHashMap<>();
        List<String> nomes = new ArrayList<>(), mudados = new ArrayList<>();
        StringBuilder lista = new StringBuilder();
        for (Caderno.Celula c : celulas) {
            if (c.soNavegador || (c.numero != 1 && !marcadas.contains(c.numero))) continue;
            nomes.add(c.numero + ") " + c.nome);
            if (c.numero != 1) lista.append(lista.length() > 0 ? "," : "").append(c.numero);
            Map<String, Object> daCelula = new LinkedHashMap<>();
            for (Caderno.Parametro p : c.parametros) {
                if (c.numero == 1 && p.nome.equals("RAMO")) continue;  // o laika_colab.py usa o ramo do GitHub
                String v = valor(c, p);
                if (v.equals(Caderno.textoDoPadrao(p))) continue;  // só o que mudou
                try {
                    daCelula.put(p.nome, Caderno.converter(p, v));
                } catch (IllegalArgumentException e) {
                    Toast.makeText(this, "Célula " + c.numero + ": " + e.getMessage(), Toast.LENGTH_LONG).show();
                    return;
                }
                mudados.add(p.nome + " = " + v);
            }
            if (!daCelula.isEmpty()) params.put(String.valueOf(c.numero), daCelula);
        }
        if (lista.length() == 0) {
            Toast.makeText(this, "Marque pelo menos uma célula.", Toast.LENGTH_SHORT).show();
            return;
        }
        String celulasPedidas = lista.toString(), json = Json.escrever(params);
        new AlertDialog.Builder(this).setTitle(hp50g() ? "Rodar no Colab (HP 50g)?" : "Rodar no Colab?")
                .setMessage(String.join("\n", nomes) + "\n\n" + rotuloGpu(gpu)
                        + (mudados.isEmpty() ? "" : "\nParâmetros: " + String.join(", ", mudados))
                        + "\n\nO Colab gasta unidades de computação enquanto a máquina estiver ligada (ela desliga "
                        + "sozinha no fim, ou em até 6 horas). Pode fechar o app: ele avisa quando terminar.")
                .setPositiveButton("Rodar", (d, w) -> rodar(celulasPedidas, json))
                .setNegativeButton("Cancelar", null).show();
    }

    /** Sem isto, com a tela apagada há muito tempo, o Android corta a internet e os avisos só chegam ao abrir o app. */
    @SuppressLint("BatteryLife")
    private void pedirSemRestricaoDeBateria() {
        PowerManager pm = getSystemService(PowerManager.class);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) return;
        new AlertDialog.Builder(this).setTitle("Avisos com o app fechado")
                .setMessage("Para os avisos do Colab chegarem na hora, mesmo com a tela apagada, o Android precisa "
                        + "liberar a Laika da economia de bateria. Toque em Liberar e depois em Permitir.")
                .setPositiveButton("Liberar", (d, w) -> startActivity(new Intent(
                        Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName()))))
                .setNegativeButton("Agora não", null).show();
    }

    private void rodar(String celulasPedidas, String parametros) {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            pedirNotificacoes.launch(Manifest.permission.POST_NOTIFICATIONS);
        }
        pedirSemRestricaoDeBateria();
        String ramo = Colab.ramo(this), g = gpu, nb = notebook;
        Toast.makeText(this, "Enviando o pedido…", Toast.LENGTH_SHORT).show();
        rede.execute(() -> {
            String msg;
            try {
                String pedido = Colab.novoPedido();
                long id = Colab.github(this).disparar(ramo, celulasPedidas, g, parametros, pedido, nb);
                Colab.vigiar(this, id, pedido, celulasPedidas);
                msg = "Pedido enviado. A máquina do Colab liga em um ou dois minutos.";
            } catch (IOException e) {
                msg = "Não consegui pedir: " + e.getMessage();
            }
            String m = msg;
            ui.post(() -> {
                Toast.makeText(this, m, Toast.LENGTH_LONG).show();
                ui.postDelayed(() -> atualizar(false), 4000);
            });
        });
    }

    // --- execuções ---

    private static String situacao(GitHub.Execucao e) {
        if (!e.terminou()) return "in_progress".equals(e.status) ? "rodando" : "na fila";
        if (e.deuCerto()) return "pronta";
        if ("cancelled".equals(e.conclusao)) return "cancelada";
        return "falhou";
    }

    private static String tituloCurto(GitHub.Execucao e) {
        String t = e.titulo == null ? "" : e.titulo;
        return t.replaceFirst("^Colab:\\s*", "").replaceAll("\\s*#\\w+$", "");
    }

    private void montarExecucoes() {
        caixaExecucoes.removeAllViews();
        if (!Colab.configurado(this) || execucoes.isEmpty()) return;
        secao(caixaExecucoes, "EXECUÇÕES");
        for (GitHub.Execucao e : execucoes) {
            LinearLayout c = cartao(caixaExecucoes);
            boolean ativa = !e.terminou(), detalhes = ativa || e.id == aberta;
            String sit = situacao(e);
            TextView t = texto(tituloCurto(e), 15, R.color.topo_texto, true);
            c.addView(t);
            int cor = sit.equals("falhou") ? R.color.perigo : sit.equals("pronta") ? R.color.azul : R.color.topo_sub;
            c.addView(texto(sit + " · " + Colab.ha(e.criada), 12, cor, true));
            c.setOnClickListener(v -> {
                aberta = aberta == e.id ? -1 : e.id;
                if (aberta == e.id && !verificacoes.containsKey(e.id)) atualizar(false);
                montarExecucoes();
            });
            if (!detalhes) continue;
            GitHub.Verificacao v = verificacoes.get(e.id);
            if (v != null) {
                if (!v.titulo.isEmpty()) {
                    TextView vt = texto(v.titulo, 14, R.color.texto_laika, false);
                    vt.setPadding(0, dp(6), 0, dp(2));
                    c.addView(vt);
                }
                for (Map<String, Object> cel : v.celulas()) {
                    String s = String.valueOf(cel.get("situacao"));
                    String icone = s.equals("ok") ? "✓" : s.equals("rodando") ? "⏳" : s.equals("erro") ? "✗"
                            : s.equals("parada") ? "■" : "·";
                    c.addView(texto("  " + icone + "  " + num(cel.get("numero")) + ") " + cel.get("nome"), 13,
                            s.equals("erro") ? R.color.perigo : R.color.texto_laika, s.equals("rodando")));
                }
                String url = v.autorizar();
                if (url != null && ativa) montarAutorizacao(c, e, url);
                if (!v.texto.isEmpty()) {
                    String[] ls = v.texto.split("\n");
                    StringBuilder ult = new StringBuilder();
                    for (int i = Math.max(0, ls.length - 12); i < ls.length; i++) ult.append(ls[i]).append('\n');
                    TextView log = texto(ult.toString().trim(), 11, R.color.texto_laika, false);
                    log.setTypeface(Typeface.MONOSPACE);
                    log.setBackgroundResource(R.drawable.campo);
                    log.setPadding(dp(10), dp(8), dp(10), dp(8));
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                    lp.topMargin = dp(8);
                    c.addView(log, lp);
                }
            } else if (ativa) {
                c.addView(texto(e.status != null && e.status.equals("in_progress")
                        ? "Preparando o GitHub Actions…" : "Esperando a vez (uma máquina do Colab por vez)…", 13, R.color.aviso, false));
            }
            LinearLayout l = linha(c);
            if (ativa) {
                TextView cancelar = botao(l, "Cancelar", false, x -> cancelar(e));
                cancelar.setTextColor(getColor(R.color.perigo));
            } else {
                botao(l, "Ver registro", false, x -> verRegistro(e));
            }
            if (e.url != null) botao(l, "Abrir no GitHub", false, x -> abrirLink(e.url));
        }
    }

    private static String num(Object o) {
        return o instanceof Number ? String.valueOf(((Number) o).intValue()) : String.valueOf(o);
    }

    private void montarAutorizacao(LinearLayout c, GitHub.Execucao e, String url) {
        LinearLayout a = new LinearLayout(this);
        a.setOrientation(LinearLayout.VERTICAL);
        a.setBackgroundResource(R.drawable.cartao_atual);
        a.setPadding(dp(12), dp(10), dp(12), dp(10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        c.addView(a, lp);
        a.addView(texto("O Colab precisa da sua autorização para usar o Google Drive", 14, R.color.topo_texto, true));
        a.addView(texto("Toque em Autorizar, entre com a sua conta Google, permita o acesso e volte aqui para tocar "
                + "em Já autorizei. A execução espera alguns minutos.", 13, R.color.texto_laika, false));
        LinearLayout l = linha(a);
        botao(l, "Autorizar", true, v -> abrirLink(url));
        botao(l, "Já autorizei", false, v -> rede.execute(() -> {
            String msg;
            try {
                Colab.github(this).avisarDriveAutorizado(Colab.ramo(this), e.id);
                msg = "Aviso enviado. O Colab continua em alguns segundos.";
            } catch (IOException erro) {
                msg = "Não consegui avisar: " + erro.getMessage();
            }
            String m = msg;
            ui.post(() -> Toast.makeText(this, m, Toast.LENGTH_LONG).show());
        }));
    }

    private void cancelar(GitHub.Execucao e) {
        new AlertDialog.Builder(this).setTitle("Cancelar a execução?")
                .setMessage("A máquina do Colab é desligada. O que já foi salvo no Drive (como o melhor checkpoint) continua lá.")
                .setPositiveButton("Cancelar execução", (d, w) -> rede.execute(() -> {
                    String msg;
                    try {
                        Colab.github(this).cancelar(e.id);
                        msg = "Cancelando… (a máquina desliga em alguns segundos)";
                    } catch (IOException erro) {
                        msg = "Não consegui cancelar: " + erro.getMessage();
                    }
                    String m = msg;
                    ui.post(() -> {
                        Toast.makeText(this, m, Toast.LENGTH_LONG).show();
                        ui.postDelayed(() -> atualizar(false), 3000);
                    });
                }))
                .setNegativeButton("Voltar", null).show();
    }

    private void verRegistro(GitHub.Execucao e) {
        Toast.makeText(this, "Buscando o registro…", Toast.LENGTH_SHORT).show();
        rede.execute(() -> {
            String r;
            try {
                r = Colab.github(this).registro(e.id, 150);
            } catch (IOException erro) {
                r = "Não consegui buscar o registro: " + erro.getMessage();
            }
            String reg = r.isEmpty() ? "(vazio)" : r;
            ui.post(() -> {
                TextView t = texto(reg, 11, R.color.texto_laika, false);
                t.setTypeface(Typeface.MONOSPACE);
                t.setTextIsSelectable(true);
                t.setPadding(dp(16), dp(8), dp(16), dp(8));
                ScrollView s = new ScrollView(this);
                s.addView(t);
                FrameLayout f = new FrameLayout(this);
                f.addView(s);
                AlertDialog d = new AlertDialog.Builder(this).setTitle(tituloCurto(e)).setView(f)
                        .setPositiveButton("OK", null).create();
                d.show();
                s.post(() -> s.fullScroll(View.FOCUS_DOWN));
            });
        });
    }

    // --- modelos prontos ---

    private void montarModelos() {
        caixaModelos.removeAllViews();
        if (!Colab.configurado(this)) return;
        secao(caixaModelos, "MODELOS PRONTOS");
        List<GitHub.Artefato> validos = new ArrayList<>();
        for (GitHub.Artefato a : artefatos) if (!a.expirado) validos.add(a);
        if (validos.isEmpty()) {
            TextView t = texto("Quando a célula 6 (exportar) rodar pelo app, o zip com o modelo novo aparece aqui "
                    + "por 14 dias. Ele também fica no Drive (LLM_Laika/laika_pacote.zip).", 13, R.color.aviso, false);
            t.setPadding(dp(4), 0, dp(4), 0);
            caixaModelos.addView(t);
            return;
        }
        SimpleDateFormat f = new SimpleDateFormat("dd/MM HH:mm", new Locale("pt", "BR"));
        for (GitHub.Artefato a : validos) {
            LinearLayout c = cartao(caixaModelos);
            c.addView(texto("Modelo de " + f.format(new Date(a.criado)), 15, R.color.topo_texto, true));
            c.addView(texto(String.format(Locale.getDefault(), "%.0f MB · %s", a.tamanho / 1048576.0, Colab.ha(a.criado)),
                    12, R.color.topo_sub, false));
            LinearLayout l = linha(c);
            // Sempre tocáveis: se já houver uma tarefa do mesmo tipo, o Motor avisa "Espere terminar".
            botao(l, "Baixar e usar", true, v -> baixar(a));
            LinearLayout l2 = linha(c);
            botao(l2, "Salvar zip", false, v -> salvarZip(a));
            botao(l2, "Publicar no GitHub", false, v -> publicar(a));
        }
    }

    /** Baixa o zip com tudo da versão para uma pasta do celular (ex.: Downloads), sem trocar o modelo em uso. */
    private void salvarZip(GitHub.Artefato a) {
        salvarArtefato = a;
        criarZip.launch("laika_" + new SimpleDateFormat("yyyy-MM-dd_HHmm", Locale.ROOT).format(new Date(a.criado)) + ".zip");
    }

    /** Lança este modelo nos releases do GitHub (o arquivo vai do artefato para o release no servidor). */
    private void publicar(GitHub.Artefato a) {
        // Vazio = automático: o nome vem do zip (NOME da célula 1) e os dados do modelo (parâmetros, contexto, val loss,
        // tokens, data) entram sempre na descrição; o texto escrito aqui vai acima deles.
        LinearLayout caixa = new LinearLayout(this);
        caixa.setOrientation(LinearLayout.VERTICAL);
        caixa.setPadding(dp(20), dp(4), dp(20), 0);
        caixa.addView(texto(String.format(Locale.getDefault(), "Release em %s com o zip deste modelo (%.0f MB). O "
                + "repositório é público. Deixe em branco para usar o nome do zip; os dados do modelo entram sempre "
                + "na descrição.", Colab.repo(this), a.tamanho / 1048576.0), 13, R.color.topo_sub, false));
        android.widget.EditText nome = new android.widget.EditText(this);
        nome.setHint("Nome (automático)");
        caixa.addView(nome);
        android.widget.EditText notas = new android.widget.EditText(this);
        notas.setHint("Descrição extra (opcional)");
        notas.setMinLines(3);
        notas.setGravity(android.view.Gravity.TOP);
        caixa.addView(notas);
        new AlertDialog.Builder(this).setTitle("Publicar no GitHub")
                .setView(caixa)
                .setPositiveButton("Publicar", (d, w) -> motor.publicarNoGithub(Colab.github(this), a,
                        nome.getText().toString(), notas.getText().toString()))
                .setNegativeButton("Cancelar", null).show();
    }

    private void baixar(GitHub.Artefato a) {
        new AlertDialog.Builder(this).setTitle("Usar este modelo?")
                .setMessage(String.format(Locale.getDefault(), "O app baixa o zip (%.0f MB), confere os arquivos e cria "
                        + "uma versão nova. A versão em uso fica guardada nos backups.", a.tamanho / 1048576.0))
                .setPositiveButton("Baixar e usar", (d, w) -> motor.baixarDoColab(Colab.github(this), a))
                .setNegativeButton("Cancelar", null).show();
    }

    // --- unidades de computação ---

    /** O saldo de unidades do Colab (última consulta, guardada) e o botão de atualizar. */
    private void montarUnidades() {
        caixaUnidades.removeAllViews();
        if (!Colab.configurado(this)) return;
        android.content.SharedPreferences p = Colab.prefs(this);
        long quando = p.getLong("unidades_quando", 0);
        float saldo = p.getFloat("unidades_saldo", Float.NaN), taxa = p.getFloat("unidades_taxa", Float.NaN);
        String erro = p.getString("unidades_erro", null);
        LinearLayout c = cartao(caixaUnidades);
        LinearLayout l = linha(c);
        TextView titulo = texto("Unidades de computação", 13, R.color.topo_sub, true);
        l.addView(titulo, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        TextView atualizar = texto(consultandoUnidades ? "consultando…" : "Atualizar", 13, R.color.azul, true);
        atualizar.setPadding(dp(12), dp(4), dp(4), dp(4));
        if (!consultandoUnidades) atualizar.setOnClickListener(v -> consultarUnidades());
        l.addView(atualizar);
        if (!Float.isNaN(saldo)) {
            c.addView(texto(String.format(Locale.getDefault(), "%.1f", saldo), 26, R.color.topo_texto, true));
            StringBuilder sb = new StringBuilder();
            if (!Float.isNaN(taxa) && taxa > 0) {
                sb.append(String.format(Locale.getDefault(), "gastando %.2f por hora agora", taxa));
            }
            sb.append(sb.length() > 0 ? " · " : "").append("consultado ").append(Colab.ha(quando));
            c.addView(texto(sb.toString(), 12, R.color.topo_sub, false));
        } else if (!consultandoUnidades && erro == null) {
            c.addView(texto("Toque em Atualizar para ver o saldo (leva cerca de um minuto).", 13, R.color.aviso, false));
        }
        if (consultandoUnidades) {
            c.addView(texto("Pedindo ao GitHub Actions para consultar o Colab (cerca de um minuto)…", 12, R.color.aviso, false));
        } else if (erro != null) {
            TextView e = texto("Última consulta: " + erro, 12, R.color.perigo, false);
            e.setPadding(0, dp(4), 0, 0);
            c.addView(e);
        }
    }

    /**
     * Dispara o workflow unidades.yml (Colab CLI: "colab usage", sem ligar máquina), espera ele terminar e lê o
     * saldo no registro. Numa thread própria: leva ~1 min e não pode segurar as outras consultas da tela.
     */
    private void consultarUnidades() {
        if (consultandoUnidades || !Colab.configurado(this)) return;
        consultandoUnidades = true;
        montarUnidades();
        String ramo = Colab.ramo(this);
        GitHub g = Colab.github(this);
        new Thread(() -> {
            GitHub.Unidades u;
            try {
                String pedido = Colab.novoPedido();
                long id = g.pedirUnidades(ramo, pedido);
                GitHub.Execucao e = null;
                long limite = System.currentTimeMillis() + 6 * 60_000L;
                while (System.currentTimeMillis() < limite) {
                    Thread.sleep(id > 0 && e == null ? 15_000 : 8_000);
                    e = id > 0 ? g.execucao(id) : g.acharUnidades(pedido);
                    if (e != null) id = e.id;
                    if (e != null && e.terminou()) break;
                }
                if (e == null || !e.terminou()) throw new IOException("a consulta demorou demais (o GitHub Actions está na fila?)");
                u = GitHub.lerUnidades(g.registro(e.id, 400));
            } catch (GitHub.Erro e) {
                u = new GitHub.Unidades();
                u.erro = e.codigo == 404 ? "o workflow unidades.yml ainda não está no branch principal do repositório"
                        : e.getMessage();
            } catch (IOException | RuntimeException e) {
                u = new GitHub.Unidades();
                u.erro = e.getMessage() == null ? e.toString() : e.getMessage();
            } catch (InterruptedException e) {
                return;
            }
            GitHub.Unidades fu = u;
            ui.post(() -> {
                consultandoUnidades = false;
                android.content.SharedPreferences.Editor ed = Colab.prefs(this).edit();
                if (fu.erro == null) {
                    ed.putFloat("unidades_saldo", (float) fu.saldo).putFloat("unidades_taxa", (float) fu.taxa)
                            .putLong("unidades_quando", System.currentTimeMillis()).remove("unidades_erro");
                } else {
                    // Guarda a hora também no erro, para não repetir a consulta toda vez que a tela abre.
                    ed.putString("unidades_erro", fu.erro).putLong("unidades_tentativa", System.currentTimeMillis());
                }
                ed.apply();
                if (!isDestroyed()) montarUnidades();
            });
        }, "laika-unidades").start();
    }

    // --- conta ---

    /** Atalhos da conexão (sem textos de ajuda): abrir o caderno no Colab e trocar o token. */
    private void montarConta() {
        caixaConta.removeAllViews();
        if (!Colab.configurado(this)) return;
        secao(caixaConta, "CONEXÃO");
        LinearLayout c = cartao(caixaConta);
        c.addView(texto("Repositório: " + Colab.repo(this), 13, R.color.texto_laika, false));
        LinearLayout l = linha(c);
        botao(l, "Abrir no Colab", false, v -> abrirLink(urlColab()));
        botao(l, "Trocar o token", false, v -> trocarToken());
    }
}
