package com.utidebio.services;

import com.alibaba.fastjson2.JSONArray;
import com.alibaba.fastjson2.JSONPObject;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.utidebio.bean.Customer;
import com.utidebio.bean.WechatBean;
import com.utidebio.db.mapper.CustomerMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import okhttp3.*;
import org.springframework.stereotype.Service;

import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * 企业微信FDA 503A数据同步程序， 获取相应数据表的待同步数据，调用企业微信的webkook写入数据
 */
@Service
public class WechatSyncService {

    @Resource
    private CustomerMapper customerMapper;

    private static OkHttpClient httpClient;
    private static ObjectMapper objectMapper;

    private static String DETAIL_URL_TPL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=6cZsNrJlLwqCgVIpMogJb0wHbXF6e6vcRFmDjgchSTAhOqRDWC9rNPMGktQUJIs5nv7W5msIdXi6mhSv5nzAE0rUF4lFQB1aYQ74czFNcCny";

    private static void init() {
        // ========== 忽略SSL证书校验，解决PKIX证书异常 ==========
        OkHttpClient.Builder builder = new OkHttpClient.Builder()
                .connectTimeout(12, TimeUnit.SECONDS)
                .readTimeout(20, TimeUnit.SECONDS)
                .retryOnConnectionFailure(true);

        try {
            TrustManager[] trustAllCerts = new TrustManager[]{
                    new X509TrustManager() {
                        @Override
                        public void checkClientTrusted(X509Certificate[] chain, String authType) {
                        }

                        @Override
                        public void checkServerTrusted(X509Certificate[] chain, String authType) {
                        }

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

//    @PostConstruct
    public void addDataToWechat() throws JsonProcessingException {

        init();

        LambdaQueryWrapper<Customer> customerLambdaQueryWrapper = new LambdaQueryWrapper<>();
        customerLambdaQueryWrapper.isNull(Customer::getWecomRecordId);

        List<Customer> customers = customerMapper.selectList(customerLambdaQueryWrapper);
        WechatBean wechatBean = new WechatBean();
        List<Map<String, Map<String, Object>>> valueList = new ArrayList<>();
        wechatBean.setAdd_records(valueList);
        for (int i = 0; i < customers.size(); i++) {

            Customer customer = customers.get(i);
            Map<String, Map<String, Object>> values = new HashMap<>();
            valueList.add(values);

            Map<String, Object> keyValue = new HashMap<>();
            values.put("values", keyValue);

            keyValue.put("fKesh1", customer.getCustomerId());
            keyValue.put("fA1W9j", customer.getCustomerName());
            keyValue.put("fzt28x", customer.getCustomerType());
            keyValue.put("fhpF1A", customer.getCountry());
            keyValue.put("ftaluh", customer.getState());
            keyValue.put("fI9B3O", customer.getCity());
            keyValue.put("fCA1nN", customer.getAddress());
            keyValue.put("fJb54g", customer.getPhone());
            keyValue.put("fi7luC", customer.getSource());
            keyValue.put("fIFZY3", customer.getSourceUrl());
            keyValue.put("fp8XJP", String.valueOf(customer.getSyncTime().getTime()));
            keyValue.put("fJlPOu", customer.getEnteredAiScreening());

            if ((i+1) % 50 == 0 || i == customers.size()-1) {

                MediaType JSON = MediaType.get("application/json; charset=utf-8");
                RequestBody body = RequestBody.create(objectMapper.writeValueAsString(wechatBean), JSON);

                Request request = new Request.Builder()
                        .url(DETAIL_URL_TPL)
                        .post(body)
                        .header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
                        .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                        .header("Accept-Language", "en-US,en;q=0.9")
//                    .header("Referer","https://www.pharmacy.texas.gov/dbsearch/")
                        .build();

                try (Response resp = httpClient.newCall(request).execute()) {
                    if (!resp.isSuccessful()) {
                        throw new Exception("http status:" + resp.code());
                    }
                    ResponseBody responseBody = resp.body();
                    String bodyString = (responseBody != null ? responseBody.string() : null);
                    if (bodyString != null) {
                        JsonNode jsonNode = objectMapper.readTree(bodyString);
                        int code = jsonNode.get("errcode").asInt();
                        if (code == 0) {
                            JsonNode addRecordsNode = jsonNode.get("add_records");
                            if(addRecordsNode.isArray()){
                                for(JsonNode recordNode : addRecordsNode){
                                    // 获取 record_id
                                    String recordId = recordNode.get("record_id").asText();
                                    // 获取 values 对象
                                    JsonNode valuesNode = recordNode.get("values");

                                    // 取某个字段，例如 fA1W9j
                                    JsonNode customerName = valuesNode.get("fA1W9j").get(0).get("text");
                                    customerMapper.updateSyncWechat(customerName.asText(), recordId);
                                }
                            }
                            System.out.println("同步到微信成功：" + code);
                        } else {
                            System.out.println("同步到微信失败：" + code);
                        }
                    }
                } catch (Exception e) {
                    System.out.println(customer.getCustomerName() + "同步到微信失败：" + e.getMessage());
                    e.printStackTrace();
                }
                valueList.clear();
                try {
                    Thread.sleep(5000);
                } catch (InterruptedException e) {
                    throw new RuntimeException(e);
                }
            }

        }
    }

    @PostConstruct
    public void updateDataToWechat() throws JsonProcessingException {

        init();

        LambdaQueryWrapper<Customer> customerLambdaQueryWrapper = new LambdaQueryWrapper<>();
        customerLambdaQueryWrapper.eq(Customer::getSyncWechat, true);
        List<Customer> customers = customerMapper.selectList(customerLambdaQueryWrapper);
        WechatBean wechatBean = new WechatBean();
        List<Map<String, Object>> valueList = new ArrayList<>();
        wechatBean.setUpdate_records(valueList);
        for (int i = 0; i < customers.size(); i++) {

            Customer customer = customers.get(i);
            if(customer.getWecomRecordId() == null || customer.getWebsite() == null){
                continue;
            }
            Map<String, Object> values = new HashMap<>();
            valueList.add(values);

            Map<String, Object> keyValue = new HashMap<>();
            values.put("values", keyValue);
            values.put("record_id", customer.getWecomRecordId());

            keyValue.put("fmDtdf", customer.getWebsite());

            if ((i+1) % 30 == 0 || i == customers.size()-1) {
//            System.out.println(objectMapper.writeValueAsString(wechatBean));
                MediaType JSON = MediaType.get("application/json; charset=utf-8");
                RequestBody body = RequestBody.create(objectMapper.writeValueAsString(wechatBean), JSON);
                DETAIL_URL_TPL = DETAIL_URL_TPL + "&debug=1";
                Request request = new Request.Builder()
                        .url(DETAIL_URL_TPL)
                        .post(body)
                        .header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
                        .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                        .header("Accept-Language", "en-US,en;q=0.9")
//                    .header("Referer","https://www.pharmacy.texas.gov/dbsearch/")
                        .build();

                try (Response resp = httpClient.newCall(request).execute()) {
                    if (!resp.isSuccessful()) {
                        throw new Exception("http status:" + resp.code());
                    }
                    ResponseBody responseBody = resp.body();
                    String bodyString = (responseBody != null ? responseBody.string() : null);
                    if (bodyString != null) {
                        JsonNode jsonNode = objectMapper.readTree(bodyString);
                        int code = jsonNode.get("errcode").asInt();
                        if (code == 0) {
//                            customerMapper.updateSyncWechat(customer.getCustomerName());
                            System.out.println("同步到微信成功：" + code);
                        } else {
                            System.out.println(customer.getCustomerName() + "同步到微信失败：" + code);
                            return;
                        }
                    }
                } catch (Exception e) {
                    System.out.println(customer.getCustomerName() + "同步到微信失败：" + e.getMessage());
                    e.printStackTrace();
                    return;
                }
                valueList.clear();
                try {
                    Thread.sleep(10000);
                } catch (InterruptedException e) {
                    throw new RuntimeException(e);
                }
            }

        }
    }

//    @PostConstruct
    public void testAdd() throws JsonProcessingException {

        init();
        WechatBean wechatBean = new WechatBean();
        List<Map<String, Map<String, Object>>> valueList = new ArrayList<>();
        wechatBean.setAdd_records(valueList);
            Map<String, Map<String, Object>> values = new HashMap<>();
            valueList.add(values);

            Map<String, Object> keyValue = new HashMap<>();
            values.put("values", keyValue);

            keyValue.put("fKesh1", "测试文本");
            keyValue.put("fA1W9j", "测试文本");
            keyValue.put("fzt28x", "测试文本");
            keyValue.put("fhpF1A", "测试文本");
            keyValue.put("ftaluh", "测试文本");
            keyValue.put("fI9B3O", "测试文本");
            keyValue.put("fCA1nN", "测试文本");
            keyValue.put("fJb54g", "测试文本");
            keyValue.put("fi7luC", "测试文本");
            keyValue.put("fIFZY3", "测试文本");
            keyValue.put("fp8XJP", "1735660800000");
            keyValue.put("fJlPOu", true);

        Map<String, Map<String, Object>> values2 = new HashMap<>();
        valueList.add(values2);
        Map<String, Object> keyValue2 = new HashMap<>();
        values2.put("values", keyValue2);

        keyValue2.put("fKesh1", "测试文本2");
        keyValue2.put("fA1W9j", "测试文本2");
        keyValue2.put("fzt28x", "测试文本2");
        keyValue2.put("fhpF1A", "测试文本2");
        keyValue2.put("ftaluh", "测试文本2");
        keyValue2.put("fI9B3O", "测试文本2");
        keyValue2.put("fCA1nN", "测试文本2");
        keyValue2.put("fJb54g", "测试文本2");
        keyValue2.put("fi7luC", "测试文本2");
        keyValue2.put("fIFZY3", "测试文本2");
        keyValue2.put("fp8XJP", "1735660800000");
        keyValue2.put("fJlPOu", true);


                MediaType JSON = MediaType.get("application/json; charset=utf-8");
                RequestBody body = RequestBody.create(objectMapper.writeValueAsString(wechatBean), JSON);

                Request request = new Request.Builder()
                        .url(DETAIL_URL_TPL)
                        .post(body)
                        .header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
                        .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                        .header("Accept-Language", "en-US,en;q=0.9")
//                    .header("Referer","https://www.pharmacy.texas.gov/dbsearch/")
                        .build();

                try (Response resp = httpClient.newCall(request).execute()) {
                    if (!resp.isSuccessful()) {
                        throw new Exception("http status:" + resp.code());
                    }
                    ResponseBody responseBody = resp.body();
                    String bodyString = (responseBody != null ? responseBody.string() : null);
                    if (bodyString != null) {
                        System.out.println(bodyString);
                        JsonNode jsonNode = objectMapper.readTree(bodyString);
                        int code = jsonNode.get("errcode").asInt();
                        if (code == 0) {
                            JsonNode addRecordsNode = jsonNode.get("add_records");
                            if(addRecordsNode.isArray()){
                                for(JsonNode recordNode : addRecordsNode){
                                    // 获取 record_id
                                    String recordId = recordNode.get("record_id").asText();
                                    // 获取 values 对象
                                    JsonNode valuesNode = recordNode.get("values");

                                    // 取某个字段，例如 fA1W9j
                                    JsonNode customerName = valuesNode.get("fA1W9j").get(0).get("text");
                                    System.out.println(customerName.asText() + " " + recordId);
                                }
                            }
                            System.out.println("同步到微信成功：" + code);
                        } else {
                            System.out.println("同步到微信失败：" + code);
                        }
                    }
                } catch (Exception e) {
                    System.out.println("同步到微信失败：" + e.getMessage());
                    e.printStackTrace();
                }
                valueList.clear();
                try {
                    Thread.sleep(100);
                } catch (InterruptedException e) {
                    throw new RuntimeException(e);
                }

    }
}


//        Map<String, Map<String, Object>> schemaMap = new HashMap<>();
//        wechatBean.setSchema(schemaMap);


//        Map<String, Object> values1 = new HashMap<>();
//        schemaMap.put("fKesh1", values1);
//        values1.put("title", "药房ID");
//        values1.put("type", "text");
//
//        Map<String, Object> values2 = new HashMap<>();
//        schemaMap.put("fA1W9j", values2);
//        values2.put("title", "药房名称");
//        values2.put("type", "text");
//
//        Map<String, Object> values3 = new HashMap<>();
//        schemaMap.put("fzt28x", values3);
//        values3.put("title", "药房类型");
//        values3.put("type", "text");
//
//        Map<String, Object> values4 = new HashMap<>();
//        schemaMap.put("fhpF1A", values4);
//        values4.put("title", "国家");
//        values4.put("type", "text");
//
//        Map<String, Object> values5 = new HashMap<>();
//        schemaMap.put("ftaluh", values5);
//        values5.put("title", "州");
//        values5.put("type", "text");
//
//        Map<String, Object> values6 = new HashMap<>();
//        schemaMap.put("fI9B3O", values6);
//        values6.put("title", "城市");
//        values6.put("type", "text");
//
//        Map<String, Object> values7 = new HashMap<>();
//        schemaMap.put("fCA1nN", values7);
//        values7.put("title", "地址");
//        values7.put("type", "text");
//
//        Map<String, Object> values8 = new HashMap<>();
//        schemaMap.put("fJb54g", values8);
//        values8.put("title", "电话");
//        values8.put("type", "text");
//
//        Map<String, Object> values9 = new HashMap<>();
//        schemaMap.put("fi7luC", values9);
//        values9.put("title", "来源");
//        values9.put("type", "text");
//
//        Map<String, Object> values10 = new HashMap<>();
//        schemaMap.put("fp8XJP", values10);
//        values10.put("title", "收集时间");
//        values10.put("type", "text");
//
//        Map<String, Object> values11 = new HashMap<>();
//        schemaMap.put("fJlPOu", values11);
//        values11.put("title", "是否已进入AI线索");
//        values11.put("type", "checkbox");
//
//        Map<String, Object> values12 = new HashMap<>();
//        schemaMap.put("fEwdgX", values12);
//        values12.put("title", "关联AI客户线索");
//        values12.put("type", "text");