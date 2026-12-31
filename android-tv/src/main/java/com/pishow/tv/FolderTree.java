package com.pishow.tv;

import java.util.*;

final class FolderTree {
    static String name(String id) {
        return id.equals("/") ? "Корневая папка" : id.substring(id.lastIndexOf('/')+1);
    }

    static int depth(String id) {
        if (id.equals("/")) return 0;
        int depth = 0;
        for (int i=0;i<id.length();i++) if (id.charAt(i)=='/') depth++;
        return depth;
    }

    static List<String> ordered(Collection<String> paths) {
        List<String> result = new ArrayList<>(paths);
        // Keep a branch together even when siblings share a prefix, e.g. "Trip 2".
        result.sort(Comparator.comparing(path -> path.equals("/") ? "" : path.replace('/', '\0')));
        return result;
    }
}
