package com.brunodevpro.laika.core;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Organização da lista de modelos: grupos escolhidos pelo usuário (cada um com as suas versões) e a ordem de tudo
 * na tela. Fica em grupos.json, separado das versões: agrupar não mexe nos modelos.
 *
 * Os modelos são identificados pelo id do backup. Chame {@link #acertar} antes de usar: tira os apagados e põe os
 * novos no alto da lista.
 */
public final class Grupos {
    /** Um grupo, ou um modelo solto (versoes null). */
    public static final class Item {
        /** Id do grupo, ou o id do modelo solto. */
        public final String id;
        public String nome;
        /** As versões do grupo, na ordem da tela; null num modelo solto. */
        public final List<String> versoes;
        /** A última versão usada do grupo (aparece no cartão dele quando nenhuma está em uso). */
        public String ultima;

        Item(String id, String nome, List<String> versoes) {
            this.id = id;
            this.nome = nome;
            this.versoes = versoes;
        }

        public boolean grupo() {
            return versoes != null;
        }
    }

    private final File arquivo;
    private final List<Item> itens = new ArrayList<>();

    public Grupos(File arquivo) {
        this.arquivo = arquivo;
        ler();
    }

    public List<Item> itens() {
        return Collections.unmodifiableList(itens);
    }

    private void ler() {
        try {
            Object o = Json.ler(new String(Files.readAllBytes(arquivo.toPath()), StandardCharsets.UTF_8));
            for (Object i : (List<?>) ((Map<?, ?>) o).get("itens")) {
                Map<?, ?> m = (Map<?, ?>) i;
                List<String> versoes = null;
                if (m.get("versoes") instanceof List) {
                    versoes = new ArrayList<>();
                    for (Object v : (List<?>) m.get("versoes")) versoes.add((String) v);
                }
                Item item = new Item((String) m.get("id"), (String) m.get("nome"), versoes);
                item.ultima = (String) m.get("ultima");
                itens.add(item);
            }
        } catch (IOException | RuntimeException e) {
            itens.clear();  // sem arquivo (ou estragado): nenhum grupo
        }
    }

    public void salvar() throws IOException {
        List<Object> lista = new ArrayList<>();
        for (Item i : itens) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", i.id);
            if (i.grupo()) {
                m.put("nome", i.nome);
                m.put("versoes", new ArrayList<Object>(i.versoes));
                m.put("ultima", i.ultima);
            }
            lista.add(m);
        }
        Map<String, Object> raiz = new LinkedHashMap<>();
        raiz.put("itens", lista);
        File parcial = new File(arquivo.getPath() + ".parcial");
        Files.write(parcial.toPath(), Json.escrever(raiz).getBytes(StandardCharsets.UTF_8));
        Files.move(parcial.toPath(), arquivo.toPath(), StandardCopyOption.REPLACE_EXISTING);
    }

    /** ids: os modelos que existem, do mais novo para o mais antigo. */
    public void acertar(List<String> ids) {
        List<String> vistos = new ArrayList<>();
        for (int i = itens.size() - 1; i >= 0; i--) {
            Item item = itens.get(i);
            if (item.grupo()) {
                item.versoes.retainAll(ids);
                vistos.addAll(item.versoes);
                if (item.versoes.isEmpty()) itens.remove(i);
            } else if (!ids.contains(item.id)) {
                itens.remove(i);
            } else {
                vistos.add(item.id);
            }
        }
        int pos = 0;
        for (String id : ids) {
            if (!vistos.contains(id)) itens.add(pos++, new Item(id, null, null));
        }
    }

    private int posicao(String id) {
        for (int i = 0; i < itens.size(); i++) if (itens.get(i).id.equals(id)) return i;
        return -1;
    }

    public Item item(String id) {
        int p = posicao(id);
        return p < 0 ? null : itens.get(p);
    }

    /** O grupo que tem o modelo, ou null. */
    public Item grupoDe(String modelo) {
        for (Item i : itens) if (i.grupo() && i.versoes.contains(modelo)) return i;
        return null;
    }

    /** Cria um grupo no lugar do modelo, já com ele dentro. */
    public Item criar(String nome, String modelo) {
        int pos = posicao(modelo);
        if (pos < 0) {  // estava em outro grupo: o novo fica logo depois dele
            Item antes = grupoDe(modelo);
            pos = antes == null ? itens.size() : posicao(antes.id) + 1;
        }
        String id = "g" + System.currentTimeMillis() + "-" + itens.size();
        Item grupo = new Item(id, nome, new ArrayList<>());
        itens.add(pos, grupo);
        mover(modelo, id);
        return grupo;
    }

    /** Põe o modelo no fim do grupo; grupo null = tira do grupo (fica solto logo depois dele). */
    public void mover(String modelo, String grupo) {
        Item de = grupoDe(modelo);
        Item para = grupo == null ? null : item(grupo);
        if (de == para && (para != null || posicao(modelo) >= 0)) return;
        int depois = -1;
        if (de != null) {
            depois = posicao(de.id) + 1;
            de.versoes.remove(modelo);
        }
        int solto = posicao(modelo);
        if (solto >= 0 && !itens.get(solto).grupo()) itens.remove(solto);
        if (para != null) {
            para.versoes.add(modelo);
        } else {
            itens.add(depois < 0 ? itens.size() : Math.min(depois, itens.size()), new Item(modelo, null, null));
        }
        if (de != null && de.versoes.isEmpty()) itens.remove(de);
    }

    /** Desfaz o grupo: as versões ficam soltas no lugar dele, na mesma ordem. */
    public void desfazer(String grupo) {
        int pos = posicao(grupo);
        if (pos < 0 || !itens.get(pos).grupo()) return;
        Item g = itens.remove(pos);
        for (String v : g.versoes) itens.add(pos++, new Item(v, null, null));
    }

    /** Sobe (-1) ou desce (+1) um grupo ou modelo solto na lista. */
    public void deslocar(String id, int passo) {
        int de = posicao(id), para = de + passo;
        if (de >= 0 && para >= 0 && para < itens.size()) Collections.swap(itens, de, para);
    }

    /** Sobe ou desce uma versão dentro do grupo dela. */
    public void deslocarNoGrupo(String modelo, int passo) {
        Item g = grupoDe(modelo);
        if (g == null) return;
        int de = g.versoes.indexOf(modelo), para = de + passo;
        if (para >= 0 && para < g.versoes.size()) Collections.swap(g.versoes, de, para);
    }
}
