package com.utidebio.fda;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.util.JSONPObject;
import com.utidebio.bean.Customer;
import com.utidebio.db.mapper.CustomerMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import okhttp3.*;
import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.select.Elements;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import java.io.File;
import java.io.InputStream;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.util.*;
import java.util.concurrent.TimeUnit;

/**
 * 德克萨斯州的同步程序
 */
@Component
public class TexasPharmaCrawler {

    // ====================== 配置 ======================
    private static final String INPUT_JSON = "texas_city.json";
    private static final String OUTPUT_JSON = "texas_pharmacy_full_result.json";
    private static final String CHECKPOINT_FILE = "crawl_checkpoint.json";

    private static final String XML_URL_TPL = "https://www.pharmacy.texas.gov/dbsearch/phy_xml.asp" +
            "?phy_lic=&phy_name=&own_name=&own_pht_lic=&phy_st1=&phy_city=%s" +
            "&phy_cnty=-1&phy_zip=&B1=Search&_search=false&nd=1789976342799&rows=100&page=1&sidx=phy_name&sord=asc";

    // 真实详情页url，使用row_id
    private static final String DETAIL_URL_TPL = "https://www.pharmacy.texas.gov/dbsearch/phy_zoom.asp?id=%s";

    private static final double SLEEP_MIN = 2.8;
    private static final double SLEEP_MAX = 7.0;
    private static final double SMALL_SLEEP_MIN = 0.6;
    private static final double SMALL_SLEEP_MAX = 1.8;
    private static final int MAX_RETRY = 3;
    private static final int TOO_MANY_SLEEP_SEC = 30;

    private static OkHttpClient httpClient;
    private static ObjectMapper objectMapper;

    // 模型定义
    static class CityItem {
        public String code;
        public String value;
    }

    static class XmlParseResult {
        public String page;
        public String total;
        public String records;
        public List<PharmaBase> rows = new ArrayList<>();
    }

    static class PharmaBase {
        public String row_id;
        public String pharmacy_name;
        public String license_id;
        public String status;
        public String street;
        public String city;
        public String state;
    }

    static class PharmaDetail {
        public String license_id;
        public String address;
        public String county;
        public String phone;
        public String url;
        public String detail_fetch_error;
    }

    static class CityOutput {
        public String query_city_code;
        public Map<String, String> meta = new HashMap<>();
        public String error;
        public List<Map<String, Object>> pharmacy_full_list = new ArrayList<>();
    }

//    @PostConstruct
    public void syncTexas() throws Exception {
        init();
        // 加载城市列表
        List<CityItem> cityList = loadCityList();
        // 加载断点：已完成城市集合
        Set<String> doneCodes = loadCheckpoint();


//        File outFile = new File(OUTPUT_JSON);
//        if(outFile.exists()){
//            allResult = objectMapper.readValue(outFile, new TypeReference<List<CityOutput>>(){});
//        }else{
//            allResult = new ArrayList<>();
//        }

        List<CityItem> todoList = new ArrayList<>();
        for(CityItem item : cityList){
            if(!doneCodes.contains(item.code)){
                todoList.add(item);
            }
        }
        System.out.printf("总城市:%d | 已完成:%d | 待采集:%d%n", cityList.size(), doneCodes.size(), todoList.size());

        int totalTodo = todoList.size();
        for(int idx = 0; idx < todoList.size(); idx++){
            CityItem cityItem = todoList.get(idx);
            String cityCode = cityItem.code;
            System.out.printf("%n==== [%d/%d] 处理城市：%s ====%n", idx+1, totalTodo, cityCode);

            CityOutput cityOut = new CityOutput();
            cityOut.query_city_code = cityCode;
            List<CityOutput> allResult = new ArrayList<>();

            String xmlUrl = String.format(XML_URL_TPL, cityCode);
            String xmlResp = safeGet(xmlUrl);
            if(xmlResp == null){
                cityOut.error = "城市列表页请求全部重试失败";
                allResult.add(cityOut);
            }else{
                XmlParseResult xmlResult = parseXml(xmlResp);
                cityOut.meta.put("page", xmlResult.page);
                cityOut.meta.put("total", xmlResult.total);
                cityOut.meta.put("records", xmlResult.records);

                for(PharmaBase base : xmlResult.rows){
                    String rowId = base.row_id;
                    System.out.printf("  -> 抓取药房 row_id: %s (license_id:%s)%n", rowId, base.license_id);
                    PharmaDetail detail = fetchDetail(rowId);
                    // 合并 base + detail
                    Map<String,Object> mergeMap = objectMapper.convertValue(base, new TypeReference<Map<String,Object>>(){});
                    mergeMap.putAll(objectMapper.convertValue(detail, new TypeReference<Map<String,Object>>(){}));
                    cityOut.pharmacy_full_list.add(mergeMap);

                    // 药房之间小随机延时
                    sleepRandom(SMALL_SLEEP_MIN, SMALL_SLEEP_MAX);
                }
                allResult.add(cityOut);
            }

            batchSave(cityOut);

            // 保存断点与输出文件
            doneCodes.add(cityCode);
//            saveCheckpoint(doneCodes);
//            objectMapper.writerWithDefaultPrettyPrinter().writeValue(outFile, allResult);

            // 城市之间大延时
            double sleepSec = getRandom(SLEEP_MIN, SLEEP_MAX);
            System.out.printf("城市[%s]处理完成，休眠 %.2fs ...%n", cityCode, sleepSec);
            TimeUnit.MILLISECONDS.sleep((long)(sleepSec*1000));
        }

        System.out.println("\n######## 全部任务完成 ########");
    }

    @Resource
    private CustomerMapper customerMapper;

    private void batchSave(CityOutput cityOut) {

        for (Map<String, Object> cityOutput : cityOut.pharmacy_full_list) {
            Customer customer = new Customer();
            customer.setCustomerId("DBCUST-"+(String)cityOutput.get("row_id"));
            customer.setCustomerName((String)cityOutput.get("pharmacy_name"));
            customer.setCustomerType("503A Pharmacy");
            customer.setCountry("United States");
            customer.setState((String)cityOutput.get("state"));
            customer.setCounty((String)cityOutput.get("county"));
            customer.setCity((String)cityOutput.get("city"));
            customer.setAddress((String)cityOutput.get("address"));
            customer.setPhone((String)cityOutput.get("phone"));
            customer.setEmail(null);
            customer.setSource("FDA WEBSITE");
            customer.setSourceUrl((String)cityOutput.get("url"));
            customer.setSyncTime(new Date());
            customer.setEnteredAiScreening(false);

            LambdaQueryWrapper<Customer> customerLambdaQueryWrapper = new LambdaQueryWrapper<>();
            customerLambdaQueryWrapper.eq(Customer::getCustomerName, customer.getCustomerName());
            boolean existFlag = customerMapper.exists(customerLambdaQueryWrapper);
            if(!existFlag){
                customerMapper.insert(customer);
//                System.out.println(customer);
            }
        }

    }

    private static void init(){
        // ========== 忽略SSL证书校验，解决PKIX证书异常 ==========
        OkHttpClient.Builder builder = new OkHttpClient.Builder()
                .connectTimeout(12, TimeUnit.SECONDS)
                .readTimeout(20, TimeUnit.SECONDS)
                .retryOnConnectionFailure(true);

        try {
            TrustManager[] trustAllCerts = new TrustManager[]{
                    new X509TrustManager() {
                        @Override
                        public void checkClientTrusted(X509Certificate[] chain, String authType) {}
                        @Override
                        public void checkServerTrusted(X509Certificate[] chain, String authType) {}
                        @Override
                        public X509Certificate[] getAcceptedIssuers() {
                            return new X509Certificate[0];
                        }
                    }
            };
            SSLContext sslContext = SSLContext.getInstance("TLS");
            sslContext.init(null, trustAllCerts, new SecureRandom());
            javax.net.ssl.SSLSocketFactory sslSocketFactory = sslContext.getSocketFactory();
            builder.sslSocketFactory(sslSocketFactory, (X509TrustManager) trustAllCerts[0]);
            builder.hostnameVerifier((hostname, session) -> true);
        } catch (Exception e) {
            e.printStackTrace();
        }
        httpClient = builder.build();

        objectMapper = new ObjectMapper();
        objectMapper.enable(SerializationFeature.INDENT_OUTPUT);
    }

    /** 读取城市json */
    private static List<CityItem> loadCityList() throws Exception {
//        File f = new File(INPUT_JSON);
//        return objectMapper.readValue(f, new TypeReference<List<CityItem>>(){});

        ClassPathResource resource = new ClassPathResource(INPUT_JSON);
        try (InputStream is = resource.getInputStream()) {
            return objectMapper.readValue(is, new TypeReference<List<CityItem>>(){});
        }
    }

    /** 加载断点 */
    private static Set<String> loadCheckpoint() throws Exception {
//        File f = new File(CHECKPOINT_FILE);
//        if(!f.exists()) return new HashSet<>();
//        List<String> list = objectMapper.readValue(f, new TypeReference<List<String>>(){});
//        return new HashSet<>(list);
        return new HashSet<>();
    }

    private static void saveCheckpoint(Set<String> doneSet) throws Exception {
        File f = new File(CHECKPOINT_FILE);
        objectMapper.writeValue(f, new ArrayList<>(doneSet));
    }

    /** http get 带重试、429处理 */
    private static String safeGet(String url) throws InterruptedException {
        int retry = 0;
        Request request = buildRequest(url);
        while(retry < MAX_RETRY){
            try(Response resp = httpClient.newCall(request).execute()){
                if(resp.code() == 429){
                    System.out.printf("[!]收到429限流，休眠 %ds%n", TOO_MANY_SLEEP_SEC);
                    TimeUnit.SECONDS.sleep(TOO_MANY_SLEEP_SEC);
                    retry++;
                    continue;
                }
                if(!resp.isSuccessful()){
                    throw new Exception("http status:"+resp.code());
                }
                ResponseBody body = resp.body();
                return body != null ? body.string() : null;
            }catch (Exception e){
                retry++;
                double wait = getRandom(2,5);
                System.out.printf("[请求异常] retry %d/%d, err:%s sleep %.1fs%n",
                        retry,MAX_RETRY,e.getMessage(),wait);
                TimeUnit.MILLISECONDS.sleep((long)(wait*1000));
            }
        }
        return null;
    }

    private static Request buildRequest(String url){
        return new Request.Builder()
                .url(url)
                .header("User-Agent","Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
                .header("Accept","text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                .header("Accept-Language","en-US,en;q=0.9")
                .header("Referer","https://www.pharmacy.texas.gov/dbsearch/")
                .build();
    }

    /** 解析列表页ISO-8859-1 XML */
    private static XmlParseResult parseXml(String xmlStr){
        XmlParseResult res = new XmlParseResult();
        try {
            Document doc = Jsoup.parse(xmlStr,"", org.jsoup.parser.Parser.xmlParser());
            res.page = doc.select("page").text();
            res.total = doc.select("total").text();
            res.records = doc.select("records").text();

            Elements rowEls = doc.select("row");
            for(Element rowEl : rowEls){
                PharmaBase base = new PharmaBase();
                base.row_id = rowEl.attr("id");
                Elements cells = rowEl.select("cell");
                if(cells.size()>=1) base.pharmacy_name = cells.get(0).text();
                if(cells.size()>=2) base.license_id = cells.get(1).text();
                if(cells.size()>=3) base.status = cells.get(2).text();
                if(cells.size()>=4) base.street = cells.get(3).text();
                if(cells.size()>=5) base.city = cells.get(4).text();
                if(cells.size()>=6) base.state = cells.get(5).text();
                res.rows.add(base);
            }
        }catch (Exception e){
            System.out.println("[XML解析异常] " + e.getMessage());
        }
        return res;
    }

    /** 抓取药房详情页面 */
    private static PharmaDetail fetchDetail(String rowId) throws InterruptedException {
        PharmaDetail detail = new PharmaDetail();
        detail.license_id = rowId;
        String url = String.format(DETAIL_URL_TPL, rowId);
        String html = safeGet(url);
        if(html == null){
            detail.detail_fetch_error = "全部重试失败";
            return detail;
        }
        try{
            Document doc = Jsoup.parse(html);
            // xpath等价选择，contains文本匹配
            detail.address = doc.selectXpath("//h3[normalize-space()='Address']/following-sibling::div[1]").text();
            detail.county = doc.selectXpath("//div[normalize-space()='County']/following-sibling::div[@class='dataval'][1]").text();
            detail.phone = doc.selectXpath("//div[normalize-space()='Phone']/following-sibling::div[@class='dataval'][1]").text();
            detail.url = url;
        }catch (Exception e){
            detail.detail_fetch_error = "解析HTML异常:"+e.getMessage();
        }
        return detail;
    }

    /** 辅助：查找包含指定文本的元素，取后面的文本值 */
    private static String selectTextContains(Document doc, String keyword){
        Elements els = doc.getElementsContainingOwnText(keyword);
        if(els.isEmpty()) return null;
        Element el = els.first();
        if(el.nextSibling() != null){
            String text = el.nextSibling().toString().trim();
            return text.isEmpty() ? null : text;
        }
        return null;
    }

    private static double getRandom(double min, double max){
        Random r = new Random();
        return min + (max-min)*r.nextDouble();
    }

    private static void sleepRandom(double min, double max) throws InterruptedException {
        double sec = getRandom(min,max);
        TimeUnit.MILLISECONDS.sleep((long)(sec*1000));
    }
}
