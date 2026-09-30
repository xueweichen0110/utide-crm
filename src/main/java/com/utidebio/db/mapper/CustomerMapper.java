package com.utidebio.db.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.utidebio.bean.Customer;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Update;

@Mapper
public interface CustomerMapper extends BaseMapper<Customer> {

    @Update("update fda_503a_pharmacy set sync_wechat=true, wecom_record_id=#{wecomId} where customer_name = #{customerName}")
    void updateSyncWechat(String customerName, String wecomId);
}
