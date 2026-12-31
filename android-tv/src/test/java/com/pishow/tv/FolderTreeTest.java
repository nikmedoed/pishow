package com.pishow.tv;

import java.util.Arrays;
import org.junit.Test;
import static org.junit.Assert.*;

public class FolderTreeTest {
    @Test public void groupsByPathComponentAndKeepsFullIds() {
        assertEquals(Arrays.asList("/","Дом","Дом/Лето","Дом/Лето/Июль","Дом 2","Дом 2/Лето"),
                FolderTree.ordered(Arrays.asList("Дом 2","Дом 2/Лето","Дом/Лето/Июль","Дом/Лето","Дом","/")));
        assertEquals("Корневая папка",FolderTree.name("/"));
        assertEquals("Июль",FolderTree.name("Дом/Лето/Июль"));
        assertEquals(2,FolderTree.depth("Дом/Лето/Июль"));
        assertEquals(0,FolderTree.depth("/"));
    }
}
