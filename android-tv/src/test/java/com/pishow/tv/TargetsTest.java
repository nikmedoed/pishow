package com.pishow.tv;

import java.util.Arrays;
import java.util.Collections;
import org.junit.Test;
import static org.junit.Assert.*;

public class TargetsTest {
    @Test public void staysInPrivateSubnet() {
        assertEquals(254, Targets.subnet("10.1.2.15", 8).size());
        assertEquals(Arrays.asList("192.168.1.29", "192.168.1.30"), Targets.subnet("192.168.1.30",30));
        assertTrue(Targets.subnet("172.32.1.10", 24).isEmpty());
        assertTrue(Targets.subnet("203.0.113.20", 24).isEmpty());
        assertFalse(Targets.privatePrefix("192.168.999."));
        assertFalse(Targets.privatePrefix(null));
    }

    @Test public void respectsExplicitUrlsAndTriesBothDefaultPorts() {
        assertEquals(Arrays.asList("http://192.168.1.28:7777","http://192.168.1.28:8000"),
                Targets.candidates("192.168.1.28"));
        assertEquals(Collections.singletonList("https://host.local"),Targets.candidates("https://host.local/"));
        assertEquals(Collections.singletonList("http://host:9333"),Targets.candidates("host:9333"));
        assertTrue(Targets.candidates("http://user@host").isEmpty());
        assertTrue(Targets.candidates("").isEmpty());
    }
}
