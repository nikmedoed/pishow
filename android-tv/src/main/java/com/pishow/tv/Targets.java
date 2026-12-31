package com.pishow.tv;

import java.util.*;
import okhttp3.HttpUrl;

final class Targets {
    static boolean privatePrefix(String prefix) {
        if (prefix == null || !prefix.matches("[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}\\.")) return false;
        String[] parts = prefix.split("\\.");
        int a = Integer.parseInt(parts[0]), b = Integer.parseInt(parts[1]);
        return b <= 255 && Integer.parseInt(parts[2]) <= 255
                && (a == 10 || a == 192 && b == 168 || a == 172 && b >= 16 && b <= 31);
    }

    static List<String> subnet(String address, int bits) {
        int split = address.lastIndexOf('.')+1;
        String prefix = address.substring(0,split);
        if (!privatePrefix(prefix) || bits < 0 || bits > 30) return Collections.emptyList();
        int size = 1 << (32-Math.max(24,bits));
        int start = Integer.parseInt(address.substring(split))/size*size;
        List<String> hosts = new ArrayList<>();
        for (int host=start+1; host<start+size-1; host++) hosts.add(prefix+host);
        return hosts;
    }

    static List<String> candidates(String value) {
        value = value.trim();
        boolean full = value.contains("://");
        HttpUrl url = HttpUrl.parse(full ? value : "http://"+value);
        if (url == null || !url.username().isEmpty() || !url.password().isEmpty()
                || url.query()!=null || url.fragment()!=null) return Collections.emptyList();
        String base = url.toString().replaceAll("/+$","");
        if (full || value.contains(":")) return Collections.singletonList(base);
        return Arrays.asList(url.newBuilder().port(7777).build().toString().replaceAll("/+$",""),
                url.newBuilder().port(8000).build().toString().replaceAll("/+$",""));
    }
}
