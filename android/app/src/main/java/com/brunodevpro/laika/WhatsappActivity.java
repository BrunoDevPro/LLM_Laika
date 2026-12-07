package com.brunodevpro.laika;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.net.Uri;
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
import android.widget.LinearLayout;
import android.widget.ScrollView;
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
import com.brunodevpro.laika.core.Modelo;
import com.brunodevpro.laika.core.Tokenizador;
import com.brunodevpro.laika.core.Whatsapp;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * A aba WhatsApp: uma conversa digitada no app (as mensagens dos outros e as suas, cada uma com o nome de quem
 * escreveu) e, enquanto você digita, as sugestões do modelo treinado com as suas conversas (célula 8 do Colab):
 * três próximas palavras e a mensagem inteira. O modelo vem pelo Treinar → Modelos prontos (ou por um arquivo) e
 * fica em files/whatsapp/modelo, separado dos modelos do chat; a conversa fica em files/whatsapp/conversa.json.
 */
public class WhatsappActivity extends ComponentActivity {
    /** O modelo carregado fica aqui enquanto o app está aberto (sair e voltar à aba não carrega de novo). */
    private static Whatsapp motorWhats;
    private static Map<String, Object> info;
    private static long carregadoDe;
    /** Uma tarefa por vez: carregar o modelo e calcular as sugestões. */
    private static final ExecutorService trabalho = Executors.newSingleThreadExecutor();

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final AtomicInteger geracao = new AtomicInteger();
    private final List<Whatsapp.Mensagem> conversa = new ArrayList<>();
    private String chat = "Conversa", falante = "";
    private boolean grupo = true;

    private LinearLayout caixaMensagens, caixaPalavras;
    private ScrollView rolagem;
    private TextView titulo, subtitulo, estado, sugestao, botaoFalante;
    private EditText campo;
    private Whatsapp.Sugestoes ultimas;
    private boolean pronto;

    private final ActivityResultLauncher<String[]> escolherArquivo = registerForActivityResult(
            new ActivityResultContracts.OpenDocument(), this::importarArquivo);

    static File pasta(android.content.Context c) {
        return new File(c.getFilesDir(), "whatsapp");
    }

    static File pastaModelo(android.content.Context c) {
        return new File(pasta(c), "modelo");
    }

    /** Um modelo novo foi instalado: o próximo acesso à aba carrega de novo. */
    static synchronized void esquecerModelo() {
        motorWhats = null;
        info = null;
        carregadoDe = 0;
    }

    @Override
    protected void onCreate(Bundle salvo) {
        EdgeToEdge.enable(this);
        super.onCreate(salvo);
        setContentView(R.layout.activity_whatsapp);
        caixaMensagens = findViewById(R.id.mensagens);
        caixaPalavras = findViewById(R.id.palavras);
        rolagem = findViewById(R.id.rolagem);
        titulo = findViewById(R.id.titulo);
        subtitulo = findViewById(R.id.subtitulo);
        estado = findViewById(R.id.estado);
        sugestao = findViewById(R.id.sugestao);
        botaoFalante = findViewById(R.id.falante);
        campo = findViewById(R.id.campo);
        findViewById(R.id.voltar).setOnClickListener(v -> finish());
        findViewById(R.id.menu).setOnClickListener(v -> menu());
        findViewById(R.id.cabecalho).setOnClickListener(v -> editarConversa());
        findViewById(R.id.enviar).setOnClickListener(v -> enviar());
        botaoFalante.setOnClickListener(v -> escolherFalante());
        sugestao.setOnClickListener(v -> {
            if (ultimas == null || ultimas.mensagem.isEmpty()) return;
            campo.setText(ultimas.mensagem);
            campo.setSelection(campo.length());
        });
        campo.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                pedirSugestoes(250);
            }
        });

        View topo = findViewById(R.id.topo), rodape = findViewById(R.id.rodape);
        int topoPad = topo.getPaddingTop(), rodapePad = rodape.getPaddingBottom();
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.raiz), (v, insets) -> {
            Insets sys = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = insets.getInsets(WindowInsetsCompat.Type.ime());
            v.setPadding(sys.left, 0, sys.right, 0);
            topo.setPadding(topo.getPaddingLeft(), topoPad + sys.top, topo.getPaddingRight(), topo.getPaddingBottom());
            rodape.setPadding(rodape.getPaddingLeft(), rodape.getPaddingTop(), rodape.getPaddingRight(),
                    rodapePad + Math.max(sys.bottom, ime.bottom));
            return WindowInsetsCompat.CONSUMED;
        });

        lerConversa();
        if (salvo != null) campo.setText(salvo.getString("rascunho", ""));
        montarMensagens();
        atualizarTopo();
        carregar();
    }

    @Override
    protected void onSaveInstanceState(Bundle s) {
        super.onSaveInstanceState(s);
        s.putString("rascunho", campo.getText().toString());
    }

    @Override
    protected void onPause() {
        salvarConversa();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        geracao.incrementAndGet();  // para as sugestões em andamento
        super.onDestroy();
    }

    // ---------- modelo ----------

    /** Carrega o modelo instalado (em segundo plano), ou mostra como conseguir um. */
    private void carregar() {
        File m = new File(pastaModelo(this), Whatsapp.MODELO);
        if (!m.exists()) {
            semModelo();
            return;
        }
        synchronized (WhatsappActivity.class) {
            if (motorWhats != null && carregadoDe == m.lastModified()) {
                modeloPronto();
                return;
            }
        }
        mostrarEstado("Carregando o modelo do WhatsApp…");
        trabalho.execute(() -> {
            try {
                File p = pastaModelo(this);
                Map<String, Object> i = lerInfo(p);
                Tokenizador tok;
                try (InputStream in = new FileInputStream(new File(p, Whatsapp.TOKENIZER))) {
                    tok = new Tokenizador(in);
                }
                int threads = Math.max(1, Math.min(8, Runtime.getRuntime().availableProcessors()));
                Modelo modelo;
                try (InputStream in = new java.io.BufferedInputStream(new FileInputStream(new File(p, Whatsapp.MODELO)),
                        1 << 16)) {
                    modelo = new Modelo(in, threads, null, getSharedPreferences("opcoes", MODE_PRIVATE).getBoolean("int8", true));
                }
                Whatsapp w = new Whatsapp(modelo, tok);
                synchronized (WhatsappActivity.class) {
                    motorWhats = w;
                    info = i;
                    carregadoDe = m.lastModified();
                }
                ui.post(this::modeloPronto);
            } catch (IOException | RuntimeException | OutOfMemoryError e) {
                ui.post(() -> {
                    mostrarEstado("Não consegui carregar o modelo: " + e.getMessage());
                    pronto = false;
                });
            }
        });
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> lerInfo(File p) throws IOException {
        return (Map<String, Object>) Json.ler(new String(Files.readAllBytes(new File(p, Whatsapp.MARCA).toPath()),
                StandardCharsets.UTF_8));
    }

    private void modeloPronto() {
        pronto = true;
        if (falante.isEmpty()) falante = eu();
        if (conversa.isEmpty() && "Conversa".equals(chat)) {
            List<Map<String, Object>> cs = conversasDoTreino();
            if (!cs.isEmpty()) {  // começa com a primeira conversa do treino (nome e se é grupo)
                chat = String.valueOf(cs.get(0).get("chat"));
                grupo = Boolean.TRUE.equals(cs.get(0).get("grupo"));
            }
        }
        atualizarTopo();
        montarMensagens();  // agora com o seu nome: as suas mensagens ficam do lado direito
        mostrarEstado(null);
        pedirSugestoes(0);
    }

    private void semModelo() {
        pronto = false;
        caixaMensagens.removeAllViews();
        TextView t = texto("Nenhum modelo do WhatsApp instalado.\n\n1. Em Treinar, rode a célula 8) WHATSAPP (com TREINAR "
                + "desmarcado, ela só manda o modelo que você já treinou).\n2. Quando terminar, em Modelos prontos, toque no "
                + "zip para importar. Ele vem para esta aba (não muda o modelo do chat).\n\nOu importe o arquivo "
                + "laika_whatsapp_….zip que a célula também grava no seu Drive.", 14, R.color.texto_laika, false);
        t.setBackgroundResource(R.drawable.cartao);
        t.setPadding(dp(16), dp(14), dp(16), dp(14));
        caixaMensagens.addView(t);
        TextView b = texto("Importar arquivo", 14, R.color.texto_usuario, true);
        b.setBackgroundResource(R.drawable.botao_primario);
        b.setPadding(dp(16), dp(10), dp(16), dp(10));
        b.setOnClickListener(v -> escolherArquivo.launch(new String[]{"application/zip", "application/octet-stream"}));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        caixaMensagens.addView(b, lp);
        atualizarTopo();
    }

    private void importarArquivo(Uri uri) {
        if (uri == null) return;
        mostrarEstado("Importando o modelo…");
        trabalho.execute(() -> {
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                if (in == null) throw new IOException("não consegui abrir o arquivo");
                Map<String, Object> i = Whatsapp.instalar(new java.io.BufferedInputStream(in, 1 << 16), pastaModelo(this));
                esquecerModelo();
                ui.post(() -> {
                    Toast.makeText(this, "Modelo \"" + i.get("nome") + "\" instalado.", Toast.LENGTH_LONG).show();
                    montarMensagens();
                    carregar();
                });
            } catch (IOException | RuntimeException e) {
                ui.post(() -> mostrarEstado("Não consegui importar: " + e.getMessage()));
            }
        });
    }

    /** Se o modelo foi treinado com o nome de quem escreve no prompt (os de antes de 07/12, sem a chave no zip). */
    private static boolean nomeNoPrompt() {
        Map<String, Object> i;
        synchronized (WhatsappActivity.class) {
            i = info;
        }
        return i == null || !Boolean.FALSE.equals(i.get("nome_no_prompt"));
    }

    private String eu() {
        Map<String, Object> i;
        synchronized (WhatsappActivity.class) {
            i = info;
        }
        Object e = i != null ? i.get("eu") : null;
        return e != null && !String.valueOf(e).trim().isEmpty() ? String.valueOf(e).trim() : "Eu";
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> conversasDoTreino() {
        List<Map<String, Object>> r = new ArrayList<>();
        Map<String, Object> i;
        synchronized (WhatsappActivity.class) {
            i = info;
        }
        Object cs = i != null ? i.get("conversas") : null;
        if (cs instanceof List) for (Object c : (List<Object>) cs) if (c instanceof Map) r.add((Map<String, Object>) c);
        return r;
    }

    // ---------- sugestões ----------

    /** Pede sugestões depois de `espera` ms sem digitar; a anterior, se ainda estiver rodando, é cancelada. */
    private void pedirSugestoes(int espera) {
        if (!pronto) return;
        int minha = geracao.incrementAndGet();
        String digitado = campo.getText().toString();
        List<Whatsapp.Mensagem> copia = new ArrayList<>(conversa);
        String c = chat, f = falante;
        boolean g = grupo;
        ui.postDelayed(() -> {
            if (geracao.get() != minha) return;
            trabalho.execute(() -> {
                Whatsapp w;
                synchronized (WhatsappActivity.class) {
                    w = motorWhats;
                }
                if (w == null || geracao.get() != minha) return;
                try {
                    // Modelos treinados desde 07/12 não recebem o nome de quem escreve (teclado unificado).
                    Whatsapp.Sugestoes s = w.sugerir(c, g, copia, nomeNoPrompt() ? f : null, digitado,
                            () -> geracao.get() != minha,
                            parcial -> ui.post(() -> {
                                if (geracao.get() == minha) mostrarSugestoes(parcial, true);
                            }));
                    if (s != null) ui.post(() -> {
                        if (geracao.get() == minha) mostrarSugestoes(s, false);
                    });
                } catch (RuntimeException | OutOfMemoryError e) {
                    ui.post(() -> mostrarEstado("Erro nas sugestões: " + e.getMessage()));
                }
            });
        }, espera);
    }

    private void mostrarSugestoes(Whatsapp.Sugestoes s, boolean soPalavras) {
        ultimas = s;
        caixaPalavras.removeAllViews();
        for (int i = 0; i < s.palavras.size(); i++) {
            String acrescimo = s.acrescimos.get(i);
            TextView chip = texto(s.palavras.get(i), 15, R.color.chip_texto, false);
            chip.setBackgroundResource(R.drawable.chip);
            chip.setPadding(dp(14), dp(7), dp(14), dp(7));
            chip.setOnClickListener(v -> {
                String atual = campo.getText().toString();
                campo.setText(atual + acrescimo + " ");
                campo.setSelection(campo.length());
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.rightMargin = dp(6);
            caixaPalavras.addView(chip, lp);
        }
        if (soPalavras) {
            sugestao.setVisibility(View.VISIBLE);
            sugestao.setText("…");
        } else if (s.mensagem.isEmpty()) {
            sugestao.setVisibility(View.GONE);
        } else {
            sugestao.setVisibility(View.VISIBLE);
            sugestao.setText("↳ " + s.mensagem);
        }
    }

    // ---------- conversa ----------

    private void enviar() {
        String t = campo.getText().toString().strip();
        if (t.isEmpty()) return;
        if (falante.isEmpty()) falante = eu();
        conversa.add(new Whatsapp.Mensagem(falante, t));
        campo.setText("");
        salvarConversa();
        montarMensagens();
        pedirSugestoes(0);
    }

    private void montarMensagens() {
        if (!new File(pastaModelo(this), Whatsapp.MODELO).exists()) {
            semModelo();
            return;
        }
        caixaMensagens.removeAllViews();
        if (conversa.isEmpty()) {
            TextView t = texto("Escreva as mensagens da conversa: toque no nome ao lado do campo para escolher quem "
                    + "está escrevendo (você ou outra pessoa). Enquanto você digita, aparecem as sugestões. Segure uma "
                    + "mensagem para apagar ou copiar.", 13, R.color.aviso, false);
            t.setPadding(dp(8), dp(8), dp(8), dp(8));
            caixaMensagens.addView(t);
        }
        String eu = eu();
        for (int i = 0; i < conversa.size(); i++) {
            Whatsapp.Mensagem m = conversa.get(i);
            boolean minha = m.nome.equals(eu);
            LinearLayout bolha = new LinearLayout(this);
            bolha.setOrientation(LinearLayout.VERTICAL);
            bolha.setBackgroundResource(minha ? R.drawable.bolha_usuario : R.drawable.bolha_laika);
            bolha.setPadding(dp(12), dp(8), dp(12), dp(8));
            if (!minha && grupo) bolha.addView(texto(m.nome, 12, R.color.azul, true));
            bolha.addView(texto(m.texto, 15, minha ? R.color.texto_usuario : R.color.texto_laika, false));
            int indice = i;
            bolha.setOnLongClickListener(v -> {
                acoesMensagem(indice);
                return true;
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.gravity = minha ? Gravity.END : Gravity.START;
            lp.topMargin = dp(4);
            if (minha) lp.leftMargin = dp(48);
            else lp.rightMargin = dp(48);
            caixaMensagens.addView(bolha, lp);
        }
        rolagem.post(() -> rolagem.fullScroll(View.FOCUS_DOWN));
    }

    private void acoesMensagem(int i) {
        Whatsapp.Mensagem m = conversa.get(i);
        new AlertDialog.Builder(this).setTitle(m.nome)
                .setItems(new String[]{"Copiar", "Apagar"}, (d, qual) -> {
                    if (qual == 0) {
                        ClipboardManager cb = getSystemService(ClipboardManager.class);
                        cb.setPrimaryClip(ClipData.newPlainText("mensagem", m.texto));
                        Toast.makeText(this, "Copiada.", Toast.LENGTH_SHORT).show();
                    } else {
                        conversa.remove(i);
                        salvarConversa();
                        montarMensagens();
                        pedirSugestoes(0);
                    }
                }).show();
    }

    private void escolherFalante() {
        Set<String> nomes = new LinkedHashSet<>();
        nomes.add(eu());
        for (Map<String, Object> c : conversasDoTreino()) {
            if (!String.valueOf(c.get("chat")).equals(chat)) continue;
            Object ps = c.get("pessoas");
            if (ps instanceof List) for (Object p : (List<?>) ps) nomes.add(String.valueOf(p));
        }
        for (Whatsapp.Mensagem m : conversa) nomes.add(m.nome);
        List<String> lista = new ArrayList<>(nomes);
        lista.add("Outro nome…");
        new AlertDialog.Builder(this).setTitle("Quem está escrevendo?")
                .setItems(lista.toArray(new String[0]), (d, i) -> {
                    if (i == lista.size() - 1) {
                        pedirTexto("Nome", "", nome -> {
                            falante = nome;
                            atualizarTopo();
                            pedirSugestoes(0);
                        });
                    } else {
                        falante = lista.get(i);
                        atualizarTopo();
                        pedirSugestoes(0);
                    }
                }).show();
    }

    /** Nome da conversa e se é grupo (escolhendo uma das conversas do treino ou escrevendo outro nome). */
    private void editarConversa() {
        if (!pronto) return;
        LinearLayout caixa = new LinearLayout(this);
        caixa.setOrientation(LinearLayout.VERTICAL);
        caixa.setPadding(dp(20), dp(8), dp(20), 0);
        EditText nome = new EditText(this);
        nome.setText(chat);
        nome.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        caixa.addView(nome);
        CheckBox ehGrupo = new CheckBox(this);
        ehGrupo.setText("É um grupo");
        ehGrupo.setChecked(grupo);
        caixa.addView(ehGrupo);
        List<Map<String, Object>> cs = conversasDoTreino();
        if (!cs.isEmpty()) {
            caixa.addView(texto("Conversas do treino (toque para usar):", 12, R.color.topo_sub, true));
            for (Map<String, Object> c : cs) {
                String n = String.valueOf(c.get("chat"));
                boolean g = Boolean.TRUE.equals(c.get("grupo"));
                TextView t = texto(n + (g ? " (grupo)" : ""), 15, R.color.azul, false);
                t.setPadding(0, dp(8), 0, dp(8));
                t.setOnClickListener(v -> {
                    nome.setText(n);
                    ehGrupo.setChecked(g);
                });
                caixa.addView(t);
            }
        }
        new AlertDialog.Builder(this).setTitle("Conversa").setView(caixa)
                .setPositiveButton("OK", (d, w) -> {
                    String n = nome.getText().toString().strip();
                    if (!n.isEmpty()) chat = n;
                    grupo = ehGrupo.isChecked();
                    salvarConversa();
                    atualizarTopo();
                    montarMensagens();
                    pedirSugestoes(0);
                })
                .setNegativeButton("Cancelar", null).show();
    }

    private void menu() {
        new AlertDialog.Builder(this).setTitle("WhatsApp")
                .setItems(new String[]{"Nome da conversa", "Limpar a conversa", "Importar modelo (arquivo)",
                        "Sobre o modelo"}, (d, i) -> {
                    if (i == 0) editarConversa();
                    else if (i == 1) {
                        new AlertDialog.Builder(this).setMessage("Apagar todas as mensagens desta conversa?")
                                .setPositiveButton("Apagar", (d2, w) -> {
                                    conversa.clear();
                                    salvarConversa();
                                    montarMensagens();
                                    pedirSugestoes(0);
                                }).setNegativeButton("Cancelar", null).show();
                    } else if (i == 2) {
                        escolherArquivo.launch(new String[]{"application/zip", "application/octet-stream"});
                    } else sobre();
                }).show();
    }

    private void sobre() {
        Map<String, Object> i;
        synchronized (WhatsappActivity.class) {
            i = info;
        }
        if (i == null) {
            Toast.makeText(this, "Nenhum modelo carregado.", Toast.LENGTH_SHORT).show();
            return;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("Nome: ").append(i.get("nome")).append("\nTreinado em: ").append(i.get("data"))
                .append("\nVocê nas conversas: ").append(eu()).append("\nJanela: ").append(i.get("contexto")).append(" tokens");
        Object v = i.get("val_loss");
        if (v instanceof Number) sb.append(String.format(java.util.Locale.getDefault(), "\nval loss: %.3f", ((Number) v).doubleValue()));
        sb.append("\n\nUsa até ").append(Whatsapp.MAX_ANTERIORES).append(" mensagens anteriores. Este modelo fica só "
                + "nesta aba e não pode ser publicado.");
        new AlertDialog.Builder(this).setTitle("Modelo do WhatsApp").setMessage(sb).setPositiveButton("OK", null).show();
    }

    private void atualizarTopo() {
        titulo.setText(pronto ? chat : "WhatsApp");
        subtitulo.setText(pronto ? (grupo ? "grupo" : "conversa individual") + " · sugestões da Laika" : "sugestões de mensagem");
        botaoFalante.setText(falante.isEmpty() ? "Eu" : falante);
        botaoFalante.setVisibility(pronto ? View.VISIBLE : View.GONE);
        campo.setEnabled(pronto);
    }

    private void mostrarEstado(String s) {
        estado.setVisibility(s == null ? View.GONE : View.VISIBLE);
        if (s != null) estado.setText(s);
    }

    private File arquivoConversa() {
        return new File(pasta(this), "conversa.json");
    }

    private void lerConversa() {
        File f = arquivoConversa();
        if (!f.exists()) return;
        try {
            JSONObject o = new JSONObject(new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8));
            chat = o.optString("chat", chat);
            grupo = o.optBoolean("grupo", true);
            falante = o.optString("falante", "");
            JSONArray ms = o.optJSONArray("mensagens");
            if (ms != null) {
                for (int i = 0; i < ms.length(); i++) {
                    JSONArray m = ms.getJSONArray(i);
                    conversa.add(new Whatsapp.Mensagem(m.getString(0), m.getString(1)));
                }
            }
        } catch (IOException | JSONException e) {
            // conversa ilegível: começa vazia
        }
    }

    private void salvarConversa() {
        try {
            JSONObject o = new JSONObject();
            o.put("chat", chat);
            o.put("grupo", grupo);
            o.put("falante", falante);
            JSONArray ms = new JSONArray();
            for (Whatsapp.Mensagem m : conversa) ms.put(new JSONArray().put(m.nome).put(m.texto));
            o.put("mensagens", ms);
            File f = arquivoConversa();
            f.getParentFile().mkdirs();
            File tmp = new File(f.getPath() + ".tmp");
            Files.write(tmp.toPath(), o.toString().getBytes(StandardCharsets.UTF_8));
            if (!tmp.renameTo(f)) throw new IOException("não consegui salvar a conversa");
        } catch (IOException | JSONException e) {
            Toast.makeText(this, "Não consegui salvar a conversa: " + e.getMessage(), Toast.LENGTH_SHORT).show();
        }
    }

    // ---------- utilidades ----------

    interface AoTexto {
        void ok(String s);
    }

    private void pedirTexto(String tituloDialogo, String inicial, AoTexto ao) {
        EditText e = new EditText(this);
        e.setText(inicial);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        LinearLayout caixa = new LinearLayout(this);
        caixa.setPadding(dp(20), dp(8), dp(20), 0);
        caixa.addView(e, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));
        new AlertDialog.Builder(this).setTitle(tituloDialogo).setView(caixa)
                .setPositiveButton("OK", (d, w) -> {
                    String s = e.getText().toString().strip();
                    if (!s.isEmpty()) ao.ok(s);
                })
                .setNegativeButton("Cancelar", null).show();
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private TextView texto(String s, float tam, int cor, boolean negrito) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(tam);
        t.setTextColor(getColor(cor));
        if (negrito) t.setTypeface(t.getTypeface(), android.graphics.Typeface.BOLD);
        return t;
    }
}
