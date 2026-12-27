package com.brunodevpro.laika.core;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

class GruposTest {
    @TempDir
    File pasta;

    private static String desenho(Grupos g) {
        List<String> r = new ArrayList<>();
        for (Grupos.Item i : g.itens()) r.add(i.grupo() ? i.nome + i.versoes : i.id);
        return String.join(" ", r);
    }

    @Test
    void agrupaOrdenaESalva() throws Exception {
        File arq = new File(pasta, "grupos.json");
        Grupos g = new Grupos(arq);
        g.acertar(Arrays.asList("c", "b", "a"));
        assertEquals("c b a", desenho(g));
        Grupos.Item ember = g.criar("Ember", "b");
        g.mover("a", ember.id);
        assertEquals("c Ember[b, a]", desenho(g));
        g.deslocarNoGrupo("a", -1);
        g.deslocar(ember.id, -1);
        g.deslocar(ember.id, -1);  // já no topo: nada muda
        assertEquals("Ember[a, b] c", desenho(g));
        g.salvar();
        Grupos lido = new Grupos(arq);
        lido.acertar(Arrays.asList("d", "c", "a"));  // apagaram o b, chegou o d
        assertEquals("d Ember[a] c", desenho(lido));
        lido.mover("a", null);  // grupo vazio some
        assertEquals("d a c", desenho(lido));
        Grupos.Item novo = lido.criar("X", "a");
        lido.mover("c", novo.id);
        lido.desfazer(novo.id);
        assertEquals("d a c", desenho(lido));
    }

    @Test
    void arquivoEstragadoNaoDerruba() throws Exception {
        File arq = new File(pasta, "g.json");
        Files.write(arq.toPath(), "{nada".getBytes());
        Grupos g = new Grupos(arq);
        g.acertar(Arrays.asList("a"));
        assertEquals("a", desenho(g));
    }

    @Test
    void perguntaSobreARespostaNaoVaiParaARag() {
        String laika = "Oi! Estou com saudade. Você pode me dizer o que está acontecendo?";
        assertFalse(Texto.querRag("Está com saudades de quem?", laika));
        assertTrue(Texto.querRag("Está com saudades de quem?"));
        assertTrue(Texto.querRag("O que é saudade?", laika));
        assertTrue(Texto.querRag("Quem descobriu o vulcão?", "Um vulcão é uma montanha."));
        assertTrue(Texto.querRag("E a capital da Itália?", "A capital da França é Paris."));
    }
}
