package com.brunodevpro.laika;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.brunodevpro.laika.core.Armazem;
import com.brunodevpro.laika.core.Grupos;

import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.IntConsumer;

/**
 * Painel flutuante (sobe do rodapé, sem trocar de tela) com os modelos do celular, pelo apelido, na ordem e nos
 * grupos que o usuário escolheu. Um toque troca de modelo; num grupo, o toque abre as versões dele; segurar dá um
 * apelido. "Organizar" muda a ordem (▲▼) e os grupos; "Versões e backups" abre a tela completa.
 */
final class SeletorModelos {
    /** Grupos abertos: continuam abertos na próxima vez que o painel aparecer. */
    private static final Set<String> abertos = new HashSet<>();

    private final Activity tela;
    private final Motor motor;
    private final Map<String, Armazem.Versao> modelos = new LinkedHashMap<>();
    private Armazem armazem;
    private Armazem.Versao atual;
    /** O backup com os mesmos arquivos do modelo em uso (é ele), ou null. */
    private String emUso;
    private Grupos grupos;
    private boolean organizando;
    private Dialog d;
    private LinearLayout lista, botoes;
    private TextView titulo, organizar;

    SeletorModelos(Activity tela, Motor motor) {
        this.tela = tela;
        this.motor = motor;
    }

    private int dp(float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, tela.getResources().getDisplayMetrics());
    }

    private TextView texto(String s, float tamanho, int cor, boolean negrito) {
        TextView t = new TextView(tela);
        t.setText(s);
        t.setTextSize(tamanho);
        t.setTextColor(tela.getColor(cor));
        if (negrito) t.setTypeface(t.getTypeface(), Typeface.BOLD);
        return t;
    }

    static String data(long t) {
        return new SimpleDateFormat("dd/MM/yyyy HH:mm", new Locale("pt", "BR")).format(new Date(t));
    }

    private void erro(String s) {
        new AlertDialog.Builder(tela).setMessage(s).setPositiveButton("OK", null).show();
    }

    private void carregar() throws IOException {
        atual = armazem.atual();
        modelos.clear();
        for (Armazem.Versao b : armazem.backups()) modelos.put(b.id, b);
        Armazem.Versao igual = armazem.backupComMesmosArquivos();
        emUso = igual == null ? null : igual.id;
        grupos = armazem.grupos();
        grupos.acertar(new ArrayList<>(modelos.keySet()));
        Grupos.Item g = emUso == null ? null : grupos.grupoDe(emUso);
        if (g != null && !emUso.equals(g.ultima)) {
            g.ultima = emUso;
            salvar();
        }
    }

    private void salvar() {
        try {
            grupos.salvar();
        } catch (IOException e) {
            erro("Não consegui guardar a organização: " + e.getMessage());
        }
    }

    void mostrar() {
        armazem = motor.armazem;
        if (armazem == null) return;
        try {
            carregar();
        } catch (IOException e) {
            erro("Erro ao ler os modelos: " + e.getMessage());
            return;
        }

        motor.preaquecerModelos();  // a troca fica mais rápida se o usuário escolher outro modelo
        d = new Dialog(tela);
        d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout raiz = new LinearLayout(tela);
        raiz.setOrientation(LinearLayout.VERTICAL);
        raiz.setBackgroundResource(R.drawable.folha);
        raiz.setPadding(dp(16), dp(10), dp(16), dp(16));

        View alca = new View(tela);
        alca.setBackgroundResource(R.drawable.alca);
        LinearLayout.LayoutParams la = new LinearLayout.LayoutParams(dp(40), dp(4));
        la.gravity = Gravity.CENTER_HORIZONTAL;
        la.bottomMargin = dp(12);
        raiz.addView(alca, la);
        LinearLayout cabeca = new LinearLayout(tela);
        cabeca.setGravity(Gravity.CENTER_VERTICAL);
        cabeca.setPadding(0, 0, 0, dp(10));
        titulo = texto("", 20, R.color.topo_texto, true);
        cabeca.addView(titulo, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        organizar = pequeno("", v -> alternarOrganizar());
        cabeca.addView(organizar);
        raiz.addView(cabeca);

        lista = new LinearLayout(tela);
        lista.setOrientation(LinearLayout.VERTICAL);
        // A altura máxima é aplicada já na primeira medida: antes, o painel abria alto (no topo) e só depois
        // encolhia para o rodapé, um pulo visível.
        int maxAltura = (int) (tela.getResources().getDisplayMetrics().heightPixels * 0.6);
        ScrollView rolagem = new ScrollView(tela) {
            @Override
            protected void onMeasure(int larguraSpec, int alturaSpec) {
                super.onMeasure(larguraSpec, View.MeasureSpec.makeMeasureSpec(maxAltura, View.MeasureSpec.AT_MOST));
            }
        };
        rolagem.addView(lista);
        raiz.addView(rolagem, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));

        botoes = new LinearLayout(tela);
        botoes.setOrientation(LinearLayout.HORIZONTAL);
        botoes.setPadding(0, dp(12), 0, 0);
        botao(botoes, "Versões e backups", true, v -> {
            d.dismiss();
            tela.startActivity(new Intent(tela, VersoesActivity.class));
        });
        botao(botoes, "Treinar", false, v -> {
            d.dismiss();
            tela.startActivity(new Intent(tela, ColabActivity.class));
        });
        raiz.addView(botoes);
        montar();

        d.setContentView(raiz);
        Window w = d.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(0));
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            w.setGravity(Gravity.BOTTOM);
            w.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            w.setDimAmount(0.4f);
            w.setWindowAnimations(android.R.style.Animation_InputMethod);
        }
        d.show();
    }

    private void alternarOrganizar() {
        // O modelo em uso que ainda não está nos backups (acabou de ser importado) é guardado, para poder ser
        // agrupado e posicionado como os outros.
        if (!organizando && emUso == null) {
            if (motor.ocupado()) {
                erro("Espere terminar: " + motor.tarefa);
                return;
            }
            try {
                armazem.fazerBackup(atual.nome);
                carregar();
            } catch (IOException e) {
                erro("Não consegui guardar o modelo em uso: " + e.getMessage());
                return;
            }
        }
        organizando = !organizando;
        montar();
    }

    private void montar() {
        titulo.setText(organizando ? "Organizar modelos" : "Modelos");
        organizar.setText(organizando ? "Concluir" : "Organizar");
        botoes.setVisibility(organizando ? View.GONE : View.VISIBLE);
        lista.removeAllViews();
        if (organizando) {
            montarOrganizar();
            return;
        }
        if (emUso == null) {
            cartao(lista, atual, true, 0, null, v -> {
                d.dismiss();
                pedirApelido(tela, motor, null, atual);
                return true;
            });
        }
        for (Grupos.Item item : grupos.itens()) {
            if (!item.grupo()) {
                cartaoModelo(item.id, null, 0);
                continue;
            }
            cartaoGrupo(item);
            if (abertos.contains(item.id)) {
                for (String id : item.versoes) cartaoModelo(id, item, dp(20));
            }
        }
    }

    private void cartaoModelo(String id, Grupos.Item grupo, int recuo) {
        Armazem.Versao v = modelos.get(id);
        boolean usando = id.equals(emUso);
        cartao(lista, v, usando, recuo, usando ? null : x -> {
            d.dismiss();
            if (grupo != null && !motor.ocupado()) {
                grupo.ultima = id;
                salvar();
            }
            confirmarUso(tela, motor, v);
        }, x -> {
            d.dismiss();
            pedirApelido(tela, motor, id, v);
            return true;
        });
    }

    /** O nome do grupo e, embaixo, a versão atual dele: a em uso ou a última usada. */
    private void cartaoGrupo(Grupos.Item g) {
        boolean usando = emUso != null && g.versoes.contains(emUso);
        String mostrada = usando ? emUso : g.versoes.contains(g.ultima) ? g.ultima : g.versoes.get(0);
        boolean aberto = abertos.contains(g.id);
        LinearLayout c = caixa(usando);
        LinearLayout textos = new LinearLayout(tela);
        textos.setOrientation(LinearLayout.VERTICAL);
        textos.addView(texto(g.nome, 16, R.color.topo_texto, true));
        int n = g.versoes.size();
        TextView sub = texto(modelos.get(mostrada).nomeExibido() + " · " + n + (n == 1 ? " versão" : " versões"),
                12, R.color.topo_sub, false);
        sub.setPadding(0, dp(2), 0, 0);
        textos.addView(sub);
        c.addView(textos, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        if (usando) marca(c);
        TextView seta = texto(aberto ? "▾" : "▸", 18, R.color.topo_sub, false);
        seta.setPadding(dp(10), 0, 0, 0);
        c.addView(seta);
        c.setOnClickListener(v -> {
            if (!abertos.remove(g.id)) abertos.add(g.id);
            montar();
        });
        por(lista, c, 0);
    }

    // ---------- organizar ----------

    private void montarOrganizar() {
        for (Grupos.Item item : grupos.itens()) {
            if (!item.grupo()) {
                linha(modelos.get(item.id).nomeExibido(), false, 0,
                        passo -> grupos.deslocar(item.id, passo), "Agrupar", () -> agrupar(item.id));
                continue;
            }
            linha(item.nome, true, 0, passo -> grupos.deslocar(item.id, passo), null, null);
            LinearLayout acoes = new LinearLayout(tela);
            acoes.addView(pequeno("Renomear grupo", v -> pedirNome("Nome do grupo", item.nome, nome -> {
                item.nome = nome;
                salvar();
                montar();
            })));
            TextView desfazer = pequeno("Desfazer grupo", v -> {
                grupos.desfazer(item.id);
                salvar();
                montar();
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.leftMargin = dp(8);
            acoes.addView(desfazer, lp);
            por(lista, acoes, dp(20));
            for (String id : item.versoes) {
                linha(modelos.get(id).nomeExibido(), false, dp(20),
                        passo -> grupos.deslocarNoGrupo(id, passo), "Tirar", () -> {
                            grupos.mover(id, null);
                            salvar();
                            montar();
                        });
            }
        }
    }

    /** Uma linha do modo Organizar: nome, ▲▼ e uma ação opcional. */
    private void linha(String nome, boolean grupo, int recuo, IntConsumer mover, String acao, Runnable fazer) {
        LinearLayout c = caixa(false);
        c.setPadding(dp(12), dp(6), dp(6), dp(6));
        c.setForeground(null);
        c.addView(texto(nome, 15, R.color.topo_texto, grupo),
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        if (acao != null) c.addView(pequeno(acao, v -> fazer.run()));
        for (int passo : new int[]{-1, 1}) {
            TextView seta = pequeno(passo < 0 ? "▲" : "▼", v -> {
                mover.accept(passo);
                salvar();
                montar();
            });
            seta.setContentDescription((passo < 0 ? "Subir " : "Descer ") + nome);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(dp(40), ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.leftMargin = dp(6);
            c.addView(seta, lp);
        }
        por(lista, c, recuo);
    }

    private void agrupar(String modelo) {
        List<Grupos.Item> existentes = new ArrayList<>();
        List<CharSequence> opcoes = new ArrayList<>();
        for (Grupos.Item i : grupos.itens()) {
            if (i.grupo()) {
                existentes.add(i);
                opcoes.add(i.nome);
            }
        }
        opcoes.add("Novo grupo…");
        new AlertDialog.Builder(tela).setTitle("Pôr em qual grupo?")
                .setItems(opcoes.toArray(new CharSequence[0]), (di, qual) -> {
                    if (qual < existentes.size()) {
                        grupos.mover(modelo, existentes.get(qual).id);
                        salvar();
                        montar();
                    } else {
                        pedirNome("Nome do grupo novo", "", nome -> {
                            grupos.criar(nome, modelo);
                            salvar();
                            montar();
                        });
                    }
                }).show();
    }

    private void pedirNome(String pergunta, String inicial, Consumer<String> pronto) {
        android.widget.EditText campo = new android.widget.EditText(tela);
        campo.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        campo.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(40)});
        campo.setText(inicial);
        campo.setSelectAllOnFocus(true);
        android.widget.FrameLayout moldura = new android.widget.FrameLayout(tela);
        moldura.setPadding(dp(20), dp(10), dp(20), 0);
        moldura.addView(campo);
        AlertDialog a = new AlertDialog.Builder(tela).setTitle(pergunta).setView(moldura)
                .setPositiveButton("Guardar", (di, w) -> {
                    String nome = campo.getText().toString().trim();
                    if (!nome.isEmpty()) pronto.accept(nome);
                })
                .setNegativeButton("Cancelar", null).create();
        if (a.getWindow() != null) a.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        a.show();
        campo.requestFocus();
    }

    // ---------- peças ----------

    private LinearLayout caixa(boolean destaque) {
        LinearLayout c = new LinearLayout(tela);
        c.setOrientation(LinearLayout.HORIZONTAL);
        c.setGravity(Gravity.CENTER_VERTICAL);
        c.setBackgroundResource(destaque ? R.drawable.cartao_atual : R.drawable.cartao);
        c.setPadding(dp(14), dp(12), dp(14), dp(12));
        c.setForeground(tela.getDrawable(R.drawable.item_menu));
        return c;
    }

    private void por(LinearLayout pai, View v, int recuo) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(8);
        lp.leftMargin = recuo;
        pai.addView(v, lp);
    }

    private void marca(LinearLayout c) {
        ImageView ok = new ImageView(tela);
        ok.setImageResource(R.drawable.ic_ok);
        c.addView(ok, new LinearLayout.LayoutParams(dp(24), dp(24)));
    }

    /** Botão pequeno (Organizar, ▲, ▼, Tirar...). */
    private TextView pequeno(String rotulo, View.OnClickListener acao) {
        TextView b = texto(rotulo, 13, R.color.chip_texto, true);
        b.setBackgroundResource(R.drawable.botao_secundario);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(12), dp(8), dp(12), dp(8));
        b.setOnClickListener(acao);
        return b;
    }

    /** O apelido em destaque e, se houver, o nome oficial embaixo, menor e em cinza. Segurar: dar um apelido. */
    private void cartao(LinearLayout pai, Armazem.Versao v, boolean usando, int recuo, View.OnClickListener acao,
                        View.OnLongClickListener segurar) {
        LinearLayout c = caixa(usando);
        LinearLayout textos = new LinearLayout(tela);
        textos.setOrientation(LinearLayout.VERTICAL);
        textos.addView(texto(v.nomeExibido(), 16, R.color.topo_texto, true));
        if (!v.nomeExibido().equals(v.nome)) {
            TextView oficial = texto(v.nome, 12, R.color.topo_sub, false);
            oficial.setPadding(0, dp(2), 0, 0);
            textos.addView(oficial);
        }
        c.addView(textos, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        if (usando) marca(c);
        if (acao != null) c.setOnClickListener(acao);
        c.setOnLongClickListener(segurar);
        por(pai, c, recuo);
    }

    /** Diálogo do apelido de um modelo (id null = o em uso). Vazio tira o apelido. */
    static void pedirApelido(Activity tela, Motor motor, String id, Armazem.Versao v) {
        android.widget.EditText campo = new android.widget.EditText(tela);
        campo.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        campo.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(40)});
        campo.setText(v.apelido == null ? "" : v.apelido);
        campo.setHint(v.nome);
        campo.setSelectAllOnFocus(true);
        android.widget.FrameLayout moldura = new android.widget.FrameLayout(tela);
        int pad = (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, 20, tela.getResources().getDisplayMetrics());
        moldura.setPadding(pad, pad / 2, pad, 0);
        moldura.addView(campo);
        AlertDialog d = new AlertDialog.Builder(tela).setTitle("Apelido do modelo").setView(moldura)
                .setPositiveButton("Guardar", (di, w) -> motor.apelidar(id, campo.getText().toString()))
                .setNeutralButton("Tirar", (di, w) -> motor.apelidar(id, ""))
                .setNegativeButton("Cancelar", null).create();
        if (d.getWindow() != null) d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        d.show();
        campo.requestFocus();
    }

    private void botao(LinearLayout linha, String rotulo, boolean primario, View.OnClickListener acao) {
        TextView b = texto(rotulo, 14, primario ? R.color.texto_usuario : R.color.chip_texto, true);
        b.setBackgroundResource(primario ? R.drawable.botao_primario : R.drawable.botao_secundario);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(14), dp(10), dp(14), dp(10));
        b.setOnClickListener(acao);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        if (linha.getChildCount() > 0) lp.leftMargin = dp(8);
        linha.addView(b, lp);
    }

    /**
     * Troca de modelo. A conversa e a memória são do chat aberto (não do modelo), então não há nada para salvar:
     * troca direto.
     */
    static void confirmarUso(Activity tela, Motor motor, Armazem.Versao b) {
        if (motor.ocupado()) {
            new AlertDialog.Builder(tela).setMessage("Espere terminar: " + motor.tarefa).setPositiveButton("OK", null).show();
            return;
        }
        motor.usarBackup(b.id);
    }

    /** Um modelo novo chegou aos backups (NOME ou PROJETO do Colab): oferece usar agora. */
    static void mostrarBackupNovo(Activity tela, Motor motor, String titulo, String texto, String id) {
        new AlertDialog.Builder(tela).setTitle(titulo).setMessage(texto)
                .setPositiveButton("Usar agora", (d, w) -> {
                    try {
                        confirmarUso(tela, motor, motor.armazem.backup(id));
                    } catch (IOException e) {
                        new AlertDialog.Builder(tela).setMessage("Erro ao abrir o backup: " + e.getMessage())
                                .setPositiveButton("OK", null).show();
                    }
                })
                .setNegativeButton("Depois", null).show();
    }
}
