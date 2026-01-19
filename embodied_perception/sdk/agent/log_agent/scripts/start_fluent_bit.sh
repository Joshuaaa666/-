#!/bin/bash

# Fluent Bit 启动脚本
# 支持初始化和启动功能，兼容Docker环境

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 打印函数
print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

print_debug() {
    echo -e "${BLUE}[DEBUG]${NC} $1"
}

# 全局变量
ROBOT_ID="robot_001"
ACCESS_TOKEN=""
# 监听的日志路径
LOG_PATH="/data/roboticsx/log"
LOG_AGENT_HOME="/data/roboticsx/log_agent"

# 获取机器IP地址（获取本机实际网卡IP）
get_machine_ip() {
    # 获取本机主要网卡IP（通过路由表确定）
    local primary_ip=$(ip route get 8.8.8.8 2>/dev/null | grep -oP 'src \K\S+' | head -1)
    if [[ -n "$primary_ip" && "$primary_ip" != "127.0.0.1" ]]; then
        echo "$primary_ip"
        return
    fi
    
    # 备用方法1：从hostname获取
    local hostname_ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    if [[ -n "$hostname_ip" && "$hostname_ip" != "127.0.0.1" ]]; then
        echo "$hostname_ip"
        return
    fi
    
    # 备用方法2：从网络接口获取第一个非回环IP
    local interface_ip=$(ip addr show 2>/dev/null | grep -oP 'inet \K[^/]+' | grep -v '127.0.0.1' | head -1)
    if [[ -n "$interface_ip" ]]; then
        echo "$interface_ip"
        return
    fi
    
    # 如果都失败，返回localhost
    echo "127.0.0.1"
}

# 验证和修复存储文件
validate_and_fix_storage() {
    print_debug "检查存储文件完整性..."
    
    local storage_path="$LOG_AGENT_HOME/storage"
    local snapshot_path="$LOG_AGENT_HOME/snapshot"
    local corrupted=false
    
    # 检查并修复损坏的 .flb 文件
    if [[ -d "$storage_path" ]]; then
        local flb_count=$(find "$storage_path" -name "*.flb" -type f 2>/dev/null | wc -l)
        if [[ $flb_count -gt 0 ]]; then
            print_debug "发现 $flb_count 个存储文件，验证中..."
            
            # 尝试检测损坏的文件（通过文件大小和时间戳异常）
            local suspicious_files=$(find "$storage_path" -name "*.flb" -type f -size 0 2>/dev/null)
            if [[ -n "$suspicious_files" ]]; then
                print_warn "发现可能损坏的存储文件（空文件）"
                corrupted=true
            fi
        fi
    fi
    
    # 检查 SQLite 数据库完整性
    if [[ -d "$snapshot_path" ]]; then
        for db_file in "$snapshot_path"/*.db; do
            if [[ -f "$db_file" ]]; then
                # 使用 sqlite3 检查数据库完整性（如果可用）
                if command -v sqlite3 &> /dev/null; then
                    if ! sqlite3 "$db_file" "PRAGMA integrity_check;" &>/dev/null; then
                        print_warn "数据库文件损坏: $db_file"
                        corrupted=true
                    fi
                fi
            fi
        done
    fi
    
    # 如果发现损坏，清理存储文件
    if [[ "$corrupted" == "true" ]]; then
        print_warn "检测到损坏的存储文件，将进行清理..."
        clean_storage_files "corrupted"
        return 1
    fi
    
    print_debug "✓ 存储文件检查通过"
    return 0
}

# 清理存储文件
clean_storage_files() {
    local reason="${1:-manual}"
    print_info "清理存储文件 (原因: $reason)..."
    
    local storage_path="$LOG_AGENT_HOME/storage"
    local snapshot_path="$LOG_AGENT_HOME/snapshot"
    local backup_path="$LOG_AGENT_HOME/storage_backup_$(date +%Y%m%d_%H%M%S)"
    
    # 创建备份（仅保留最近3个备份）
    if [[ -d "$storage_path" ]] || [[ -d "$snapshot_path" ]]; then
        print_debug "创建备份到: $backup_path"
        mkdir -p "$backup_path"
        
        if [[ -d "$storage_path" ]]; then
            cp -r "$storage_path" "$backup_path/storage" 2>/dev/null || true
        fi
        if [[ -d "$snapshot_path" ]]; then
            cp -r "$snapshot_path" "$backup_path/snapshot" 2>/dev/null || true
        fi
        
        # 清理旧备份，只保留最近3个
        local backup_count=$(find "$LOG_AGENT_HOME" -maxdepth 1 -type d -name "storage_backup_*" | wc -l)
        if [[ $backup_count -gt 3 ]]; then
            print_debug "清理旧备份..."
            find "$LOG_AGENT_HOME" -maxdepth 1 -type d -name "storage_backup_*" | sort | head -n -3 | xargs rm -rf
        fi
    fi
    
    # 清理存储文件
    if [[ -d "$storage_path" ]]; then
        print_debug "清理存储目录: $storage_path"
        rm -rf "$storage_path"/*
    fi
    
    # 清理数据库文件
    if [[ -d "$snapshot_path" ]]; then
        print_debug "清理数据库文件: $snapshot_path"
        rm -f "$snapshot_path"/*.db "$snapshot_path"/*.db-wal "$snapshot_path"/*.db-shm
    fi
    
    print_info "✓ 存储文件清理完成"
    print_warn "注意: 日志采集将从当前位置重新开始，可能会有少量日志重复"
}

# 初始化函数
init_fluent_bit() {
    print_info "初始化 Fluent Bit 环境..."
    
    # 创建必要的目录
    print_debug "创建目录结构..."
    mkdir -p "$LOG_PATH" "$LOG_AGENT_HOME/snapshot" "$LOG_AGENT_HOME/etc" "$LOG_AGENT_HOME/log" "$LOG_AGENT_HOME/storage"
    
    # 检查目录权限
    print_debug "检查目录权限..."
    
    # 检查LOG_PATH是否可读
    if [[ ! -r "$LOG_PATH" ]]; then
        print_warn "警告: 日志目录 $LOG_PATH 不可读，可能影响日志收集"
    else
        print_debug "✓ 日志目录可读"
    fi
    
    # 检查LOG_AGENT_HOME是否可写
    if [[ ! -w "$LOG_AGENT_HOME" ]]; then
        print_warn "警告: log_agent主目录 $LOG_AGENT_HOME 不可写，可能影响log_agent运行"
    else
        print_debug "✓ log_agent主目录可写"
    fi
    
    print_info "✓ 初始化完成"
    print_info "注意: 请确保当前用户有足够的权限访问日志目录"
}

# 获取机器信息（用于配置文件替换）
MACHINE_IP="${MACHINE_IP:-$(get_machine_ip)}"
HOSTNAME="${HOSTNAME:-$(hostname)}"

# 显示帮助信息
show_help() {
    echo "Fluent Bit 启动脚本"
    echo "=================="
    echo ""
    echo "用法: $0 [命令] [参数]"
    echo ""
    echo "命令:"
    echo "  start [robot_id] [access_token] [log_path] [log_agent_home]  启动 Fluent Bit"
    echo "  init                             仅执行初始化"
    echo "  help                             显示此帮助"
    echo ""
    echo "示例:"
    echo "  $0 start robot_001 your-token"
    echo "  $0 init"
    echo "  $0 help"
    echo ""
}

# 解析命令行参数
parse_args() {
    local args=("$@")
    local command="${1:-start}"
    
    case "$command" in
        "start")
            # 处理 start 命令的参数
            if [ ${#args[@]} -gt 1 ]; then
                ROBOT_ID="${args[1]}"
            fi
            if [ ${#args[@]} -gt 2 ]; then
                ACCESS_TOKEN="${args[2]}"
            fi
            if [ ${#args[@]} -gt 3 ]; then
                LOG_PATH="${args[3]}"
            fi
            if [ ${#args[@]} -gt 4 ]; then
                LOG_AGENT_HOME="${args[4]}"
            fi
            ;;
        "init")
            init_fluent_bit
            exit 0
            ;;
        "help"|"-h"|"--help")
            show_help
            exit 0
            ;;
        *)
            # 兼容旧版本调用方式（直接传参数）
            ROBOT_ID="${args[0]:-robot_001}"
            if [ ${#args[@]} -gt 1 ]; then
                ACCESS_TOKEN="${args[1]}"
            fi
            if [ ${#args[@]} -gt 2 ]; then
                LOG_PATH="${args[2]}"
            fi
            if [ ${#args[@]} -gt 3 ]; then
                LOG_AGENT_HOME="${args[3]}"
            fi
            ;;
    esac
}

# 启动 Fluent Bit 主函数
start_fluent_bit() {
    print_info "启动 Fluent Bit..."
    
    # 检查必需的参数
    if [ -z "$ACCESS_TOKEN" ]; then
        print_error "ACCESS_TOKEN 是必需的"
        print_info "用法: $0 start [robot_id] [access_token]"
        exit 1
    fi
    
    # 验证存储文件完整性
    if ! validate_and_fix_storage; then
        print_warn "存储文件已清理，将从当前位置开始采集"
    fi
    
    print_info "配置信息:"
    print_info "  Robot ID: $ROBOT_ID"
    print_info "  Machine IP: $MACHINE_IP"
    print_info "  Hostname: $HOSTNAME"
    print_info "  Log Path: $LOG_PATH"
    print_info "  Log Agent Path: $LOG_AGENT_HOME"
    print_info "  Access Token: ${ACCESS_TOKEN:0:10}..."
    
    # 查找fluent-bit二进制文件路径
    local fluent_bit_bin=""
    if command -v fluent-bit &> /dev/null; then
        fluent_bit_bin="fluent-bit"
    elif [ -f "/opt/fluent-bit/bin/fluent-bit" ]; then
        fluent_bit_bin="/opt/fluent-bit/bin/fluent-bit"
    elif [ -f "/usr/bin/fluent-bit" ]; then
        fluent_bit_bin="/usr/bin/fluent-bit"
    elif [ -f "/usr/local/bin/fluent-bit" ]; then
        fluent_bit_bin="/usr/local/bin/fluent-bit"
    else
        print_error "fluent-bit 二进制文件未找到!"
        print_error "请确保 fluent-bit 已安装并在 PATH 中"
        exit 1
    fi
    
    print_debug "使用 fluent-bit 二进制: $fluent_bit_bin"
    
    # 设置配置文件路径
    local script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    local template_config="$script_dir/../config/fluent-bit.conf"
    local parsers_config="$script_dir/../config/parsers.conf"
    local runtime_config="$LOG_AGENT_HOME/etc/fluent-bit-runtime-$$.conf"
    local runtime_parsers="$LOG_AGENT_HOME/etc/fluent-bit-parsers-$$.conf"
    
    # 检查配置文件
    if [ ! -f "$template_config" ]; then
        print_error "配置文件模板未找到: $template_config"
        exit 1
    fi
    
    if [ ! -f "$parsers_config" ]; then
        print_error "解析器配置文件未找到: $parsers_config"
        exit 1
    fi
    
    # 复制解析器配置文件
    print_debug "复制解析器配置文件..."
    cp "$parsers_config" "$runtime_parsers"
    chmod 600 "$runtime_parsers"
    
    # 生成运行时配置文件
    print_debug "生成运行时配置文件..."
    sed -e "s/__ROBOT_ID__/$ROBOT_ID/g" \
        -e "s/__MACHINE_IP__/$MACHINE_IP/g" \
        -e "s/__HOSTNAME__/$HOSTNAME/g" \
        -e "s|__LOG_PATH__|$LOG_PATH|g" \
        -e "s|__LOG_AGENT_HOME__|$LOG_AGENT_HOME|g" \
        -e "s/__ACCESS_TOKEN__/$ACCESS_TOKEN/g" \
        -e "s|Parsers_File parsers.conf|Parsers_File $runtime_parsers|g" \
        "$template_config" > "$runtime_config"
    
    chmod 600 "$runtime_config"
    
    # 清理函数
    cleanup() {
        print_debug "清理运行时配置文件..."
        rm -f "$runtime_config" "$runtime_parsers"
    }
    
    # 设置信号处理
    trap cleanup EXIT INT TERM
    
    # 启动 Fluent Bit（带重试机制）
    print_info "启动 Fluent Bit (守护进程模式)..."
    print_info "日志将写入: $LOG_AGENT_HOME/log/fluent-bit.log"
    
    local max_retries=2
    local retry_count=0
    local started=false
    
    while [[ $retry_count -le $max_retries ]]; do
        if [[ $retry_count -gt 0 ]]; then
            print_warn "第 $retry_count 次重试启动..."
        fi
        
        # 尝试启动
        $fluent_bit_bin -c "$runtime_config"
        
        # 检查启动状态
        sleep 2
        if pgrep -f "fluent-bit.*$runtime_config" > /dev/null; then
            local pid=$(pgrep -f "fluent-bit.*$runtime_config")
            print_info "✓ Fluent Bit 启动成功 (守护进程)"
            print_info "✓ 进程ID: $pid"
            print_info "✓ 日志文件: $LOG_AGENT_HOME/log/fluent-bit.log"
            print_info "✓ 监控命令: tail -f $LOG_AGENT_HOME/log/fluent-bit.log"
            started=true
            break
        fi
        
        # 检查日志中是否有存储格式错误
        if [[ -f "$LOG_AGENT_HOME/log/fluent-bit.log" ]]; then
            if grep -q "storage.*format error\|corrupted\|invalid" "$LOG_AGENT_HOME/log/fluent-bit.log" 2>/dev/null; then
                print_error "检测到存储文件损坏错误"
                
                if [[ $retry_count -lt $max_retries ]]; then
                    print_warn "自动清理损坏的存储文件..."
                    clean_storage_files "startup_error"
                    ((retry_count++))
                    sleep 1
                    continue
                fi
            fi
        fi
        
        ((retry_count++))
    done
    
    if [[ "$started" != "true" ]]; then
        print_error "✗ Fluent Bit 启动失败（已重试 $max_retries 次）"
        if [[ -f "$LOG_AGENT_HOME/log/fluent-bit.log" ]]; then
            print_error "最近的错误日志:"
            tail -20 "$LOG_AGENT_HOME/log/fluent-bit.log" | grep -i "error\|fail" || tail -20 "$LOG_AGENT_HOME/log/fluent-bit.log"
        fi
        exit 1
    fi
}

# 写入状态文件（用于远程监控）
write_status_file() {
    local status_file="$LOG_AGENT_HOME/status/agent_status.json"
    local status="${1:-unknown}"
    local message="${2:-}"
    local timestamp=$(date -Iseconds)
    
    mkdir -p "$LOG_AGENT_HOME/status"
    
    cat > "$status_file" << EOF
{
  "status": "$status",
  "message": "$message",
  "timestamp": "$timestamp",
  "robot_id": "$ROBOT_ID",
  "machine_ip": "$MACHINE_IP",
  "hostname": "$HOSTNAME",
  "log_path": "$LOG_PATH",
  "pid": $(pgrep -f "fluent-bit.*fluent-bit-runtime" | head -1 || echo "null"),
  "version": "$(fluent-bit --version 2>/dev/null | head -1 || echo 'unknown')"
}
EOF
    
    chmod 644 "$status_file"
}

# 主程序入口
main() {
    # 解析命令行参数
    parse_args "$@"
    
    # 检查并执行初始化
    init_fluent_bit
    
    # 启动 Fluent Bit
    start_fluent_bit
    
    # 写入状态文件
    if pgrep -f "fluent-bit.*fluent-bit-runtime" > /dev/null; then
        write_status_file "running" "Fluent Bit started successfully"
    else
        write_status_file "failed" "Failed to start Fluent Bit"
    fi
}

# 如果脚本被直接执行（不是被source）
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
