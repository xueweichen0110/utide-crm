package com.utidebio.bean;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 企业微信同步对象，写数据时不需要 schema
 */
public class WechatBean {
//    private Map<String, Map<String, Object>> schema = new HashMap<>();
    private List<Map<String, Map<String, Object>>> add_records;
    private List<Map<String, Object>> update_records;

//    public Map<String, Map<String, Object>> getSchema() {
//        return schema;
//    }
//
//    public void setSchema(Map<String, Map<String, Object>> schema) {
//        this.schema = schema;
//    }

    public List<Map<String, Map<String, Object>>> getAdd_records() {
        return add_records;
    }

    public void setAdd_records(List<Map<String, Map<String, Object>>> add_records) {
        this.add_records = add_records;
    }

    public List<Map<String, Object>> getUpdate_records() {
        return update_records;
    }

    public void setUpdate_records(List<Map<String, Object>> update_records) {
        this.update_records = update_records;
    }
}
