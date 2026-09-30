package com.utidebio.util;

import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class WebsitePicker {

    // 已知的目录站、新闻站、词典站等，出现即降权
    private static final Set<String> DIRECTORY_DOMAINS = Set.of(
            "healthgrades", "mapquest", "yelp", "yellowpages", "yellowbook",
            "gunmade", "apple.com", "google.com", "bing.com", "foursquare",
            "facebook", "twitter", "linkedin", "instagram",
            "abcnews", "youdao", "dict.", "wikipedia", "indeed",
            "glassdoor", "bbb.org", "manta", "superpages", "citysearch",
            "nicelocal", "cylex", "chamberofcommerce", "bizapedia",
            "zoominfo", "dnb.com", "bloomberg"
    );

    // 通用后缀词，提取品牌时要剥离
    private static final Set<String> GENERIC_WORDS = Set.of(
            "pharmacy", "drug", "drugs", "drugstore", "rx", "inc", "llc",
            "corp", "corporation", "co", "company", "ltd", "the",
            "medical", "health", "healthcare", "clinic", "center", "centre",
            "home", "care", "specialty", "compounding", "hospital"
    );

    public static void main(String[] args) {
        String dba = "THREE BEARS PHARMACY #60";
        String city = "WASILLA";
        String state = "AK";

        List<SearchItem> items = List.of(
                new SearchItem("Three Bears Pharmacy #60 in Palmer, AK - Healthgrades",
                        "https://healthgrades.com/pharmacy/three-bears-pharmacy-60-pag6mh",
                        "Three Bears Pharmacy#60 in Palmer,AK ..."),
                new SearchItem("Four Corners/Palmer Three Bears - Three Bears Alaska",
                        "https://threebearsalaska.com/stores/four-corners-palmer-three-bears",
                        "Three Bears Palmer/Four Corners ..."),
                new SearchItem("Three Bears Alaska - GunMade",
                        "http://gunmade.com/stores/alaska/wasilla/three-bears-outpost-85-386530/",
                        "Three Bears Alaska WASILLA ..."),
                new SearchItem("Serving Alaska Since 1980 - Three Bears Alaska",
                        "https://threebearsalaska.com",
                        "For over four decades, Three Bears has been ..."),
                new SearchItem("Animals", "https://abcnews.go.com/alerts/Animals", "...")
        );

        SearchItem best = pickBestWebsite(dba, city, state, items);
        if (best == null) {
            System.out.println("未找到可信官网");
        } else {
            System.out.println("最佳官网: " + best.link);
            System.out.println("标题: " + best.title);
        }
    }

    public static SearchItem pickBestWebsite(String dba, String city, String state,
                                             List<SearchItem> items) {
        List<String> brandList = extractBrand(dba);          // "THREE BEARS"

        SearchItem best = null;
        double bestScore = 0;
        double MIN_SCORE = 0.5; // 低于此分视为不可信

        for (SearchItem item : items) {
            for (int i=0;i<brandList.size();i++) {
                String brandCompact = brandList.get(i).replace(" ", ""); // "THREEBEARS"
                double s = score(item, brandList.get(i), brandCompact, city, state);
                if (s > bestScore) {
                    bestScore = s;
                    best = item;
                }
            }
        }

        return bestScore >= MIN_SCORE ? best : null;
    }

    private static double score(SearchItem item, String brand, String brandCompact,
                                String city, String state) {
        String url = item.link.toLowerCase();
        String title = item.title.toLowerCase();
        String snippet = item.snippet == null ? "" : item.snippet.toLowerCase();

        // 1) 目录站/新闻站直接大幅扣分
        for (String d : DIRECTORY_DOMAINS) {
            if (url.contains(d)) {
                return -1.0; // 一票否决
            }
        }

        double s = 0;

        // 2) 域名匹配品牌（最强信号）
        String host = extractHost(url); // "threebearsalaska.com"
        if (host.contains(brandCompact.toLowerCase())) {
            s += 0.6;
        }

        // 3) 标题以品牌开头
        if (title.startsWith(brand.toLowerCase())) {
            s += 0.2;
        } else if (title.contains(brand.toLowerCase())) {
            s += 0.1;
        }

        // 4) 标题/snippet 里出现城市或州
        if (title.contains(city.toLowerCase()) || snippet.contains(city.toLowerCase())) {
            s += 0.1;
        }
        if (title.contains(state.toLowerCase()) || snippet.contains(state.toLowerCase())) {
            s += 0.05;
        }

        // 5) 标题里明确是别的门店号，轻微扣分（不致命）
        String storeNum = extractStoreNumber(item.title);
        if (storeNum != null && !storeNum.equals(extractStoreNumber(brand))) {
            s -= 0.05;
        }

        // 6) 完全不含品牌词的，扣分
        if (!title.contains(brand.toLowerCase())
                && !host.contains(brandCompact)
                && !snippet.contains(brand.toLowerCase())) {
            s -= 0.4;
        }

        return s;
    }

    // ============ 品牌词提取 ============
    static List<String> extractBrand(String dba) {
        if (dba == null) return new ArrayList<>();
        // 去掉 #数字
        String s = dba.replaceAll("#\\s*\\d+", " ");
        // 去掉括号内容
        s = s.replaceAll("\\([^)]*\\)", " ");
        // 按非字母数字分割
        String[] tokens = s.split("[^A-Za-z0-9]+");
        List<String> keep = new ArrayList<>();
        for (String t : tokens) {
            if (t.isEmpty()) continue;
            if (GENERIC_WORDS.contains(t.toLowerCase())) continue;
            if (t.matches("\\d+")) continue;
            keep.add(t);
        }
        // 品牌词最多保留前 3 个，避免过长
        if (keep.size() > 3) keep = keep.subList(0, 3);
//        return String.join(" ", keep).toUpperCase();
        return keep;
    }

    static String extractStoreNumber(String s) {
        if (s == null) return null;
        Matcher m = Pattern.compile("#\\s*(\\d+)").matcher(s);
        return m.find() ? m.group(1) : null;
    }

    static String extractHost(String url) {
        try {
            String u = url;
            int idx = u.indexOf("://");
            if (idx >= 0) u = u.substring(idx + 3);
            int slash = u.indexOf('/');
            if (slash >= 0) u = u.substring(0, slash);
            if (u.startsWith("www.")) u = u.substring(4);
            return u;
        } catch (Exception e) {
            return url;
        }
    }

    // ============ 数据类 ============
    static class SearchItem {
        String title;
        String link;
        String snippet;

        SearchItem(String title, String link, String snippet) {
            this.title = title;
            this.link = link;
            this.snippet = snippet;
        }
    }
}