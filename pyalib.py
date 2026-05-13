# pyalib.py - 汇编指令虚拟机库
import re
from collections import OrderedDict

class InvalidSpecification(Exception):
    """寄存器规格无效异常"""
    pass

class AVM:
    """汇编虚拟机：模拟寄存器、栈和标准汇编指令"""
    
    _valid_sizes = {8, 16, 32, 64}
    
    def __init__(self):
        self.registers = OrderedDict()  # 保持寄存器顺序
        self.memory = bytearray()       # 栈内存
        self.stack_pointer = 0          # 栈指针（指向栈顶）
        self.__stacksize__ = "0KB"      # 默认栈大小
        self._parse_stack_size("0KB")
        self.flags = {                  # 状态标志位
            'ZF': False,  # 零标志
            'CF': False,  # 进位标志
            'OF': False,  # 溢出标志
            'SF': False   # 符号标志
        }
    
    def _parse_stack_size(self, size_str):
        """解析栈大小字符串，如 '1MB', '512KB', '256B'"""
        match = re.match(r'(\d+)(KB|MB|B)$', size_str, re.IGNORECASE)
        if not match:
            raise ValueError(f"Invalid stack size format: {size_str}")
        
        value, unit = int(match.group(1)), match.group(2).upper()
        if unit == 'B':
            size_bytes = value
        elif unit == 'KB':
            size_bytes = value * 1024
        elif unit == 'MB':
            size_bytes = value * 1024 * 1024
        
        self.memory = bytearray(size_bytes)
        self.stack_pointer = size_bytes  # 栈顶初始指向最高地址（向下增长）
    
    def __setattr__(self, name, value):
        """拦截 __stacksize__ 的设置"""
        if name == '__stacksize__':
            if isinstance(value, str):
                self._parse_stack_size(value)
            else:
                raise TypeError("__stacksize__ must be a string like '1MB'")
        else:
            super().__setattr__(name, value)
    
    def reg(self, name, bits):
        """注册一个寄存器，bits 必须是 8/16/32/64"""
        if bits not in self._valid_sizes:
            raise InvalidSpecification(f"Invalid register size {bits} bits. Allowed: 8, 16, 32, 64")
        
        if name in self.registers:
            raise ValueError(f"Register {name} already exists")
        
        # 存储寄存器值（使用 int 类型，但限制位宽）
        self.registers[name] = {'size': bits, 'value': 0}
    
    def _get_reg_value(self, reg_name):
        """获取寄存器值"""
        if reg_name not in self.registers:
            raise ValueError(f"Register {reg_name} not found")
        return self.registers[reg_name]['value']
    
    def _set_reg_value(self, reg_name, value):
        """设置寄存器值（自动进行位宽截断）"""
        if reg_name not in self.registers:
            raise ValueError(f"Register {reg_name} not found")
        
        size = self.registers[reg_name]['size']
        mask = (1 << size) - 1
        self.registers[reg_name]['value'] = value & mask
        
        # 更新标志位（针对通用寄存器操作）
        self._update_flags(value & mask, size)
        return self.registers[reg_name]['value']
    
    def _update_flags(self, value, size):
        """更新状态标志位"""
        max_val = 1 << size
        self.flags['ZF'] = (value == 0)
        self.flags['SF'] = (value >> (size - 1)) == 1
        # CF 和 OF 需要根据具体操作更新，这里简单实现
    
    def _read_memory(self, address, size_bytes):
        """从内存读取数据（小端序）"""
        if address + size_bytes > len(self.memory):
            raise MemoryError("Stack overflow")
        value = 0
        for i in range(size_bytes):
            value |= (self.memory[address + i] << (i * 8))
        return value
    
    def _write_memory(self, address, value, size_bytes):
        """写入内存（小端序）"""
        if address + size_bytes > len(self.memory):
            raise MemoryError("Stack overflow")
        for i in range(size_bytes):
            self.memory[address + i] = (value >> (i * 8)) & 0xFF
    
    # ========== 标准汇编指令实现 ==========
    
    def mov(self, dest, src):
        """mov 指令：将 src 的值移动到 dest"""
        # 处理立即数
        if isinstance(src, int):
            src_val = src
        # 处理寄存器
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        # 目标为寄存器
        if isinstance(dest, str) and dest.startswith('R'):
            self._set_reg_value(dest, src_val)
        else:
            raise TypeError(f"Invalid destination: {dest}")
    
    def add(self, dest, src):
        """add 指令：dest = dest + src"""
        dest_val = self._get_reg_value(dest)
        if isinstance(src, int):
            src_val = src
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        result = dest_val + src_val
        size = self.registers[dest]['size']
        mask = (1 << size) - 1
        
        # 更新进位和溢出标志
        self.flags['CF'] = (result > mask)
        self.flags['OF'] = ((dest_val ^ result) & (src_val ^ result) & (1 << (size-1))) != 0
        
        self._set_reg_value(dest, result)
    
    def sub(self, dest, src):
        """sub 指令：dest = dest - src"""
        dest_val = self._get_reg_value(dest)
        if isinstance(src, int):
            src_val = src
        elif isinstance(src, str) and src.startswith('R'):
            src_val = self._get_reg_value(src)
        else:
            raise TypeError(f"Invalid source: {src}")
        
        result = dest_val - src_val
        size = self.registers[dest]['size']
        
        # 更新借位标志
        self.flags['CF'] = (dest_val < src_val)
        
        self._set_reg_value(dest, result)
    
    def push(self, src):
        """push 指令：将 src 压栈"""
        if isinstance(src, str) and src.startswith('R'):
            value = self._get_reg_value(src)
            size_bytes = self.registers[src]['size'] // 8
        elif isinstance(src, int):
            value = src
            size_bytes = 4  # 默认 4 字节
        else:
            raise TypeError(f"Invalid source: {src}")
        
        self.stack_pointer -= size_bytes
        self._write_memory(self.stack_pointer, value, size_bytes)
    
    def pop(self, dest):
        """pop 指令：出栈到 dest"""
        if not (isinstance(dest, str) and dest.startswith('R')):
            raise TypeError(f"Invalid destination: {dest}")
        
        size_bytes = self.registers[dest]['size'] // 8
        value = self._read_memory(self.stack_pointer, size_bytes)
        self._set_reg_value(dest, value)
        self.stack_pointer += size_bytes
    
    def cmp(self, left, right):
        """cmp 指令：比较 left 和 right，设置标志位"""
        if isinstance(left, str) and left.startswith('R'):
            left_val = self._get_reg_value(left)
        else:
            left_val = left
        
        if isinstance(right, str) and right.startswith('R'):
            right_val = self._get_reg_value(right)
        else:
            right_val = right
        
        result = left_val - right_val
        size = max(64, left_val.bit_length(), right_val.bit_length())  # 临时尺寸
        
        self.flags['ZF'] = (result == 0)
        self.flags['SF'] = (result < 0)
        self.flags['CF'] = (left_val < right_val)
    
    def jmp(self, address):
        """jmp 无条件跳转（占位，实际需配合 PC）"""
        # 实际使用需配合程序计数器，此处仅模拟语义
        print(f"Jump to {address}")
    
    def je(self, address):
        """je 相等时跳转（ZF=1）"""
        if self.flags['ZF']:
            print(f"Jump to {address}")
    
    def jne(self, address):
        """jne 不相等时跳转（ZF=0）"""
        if not self.flags['ZF']:
            print(f"Jump to {address}")
    
    def inc(self, reg):
        """inc 寄存器自增 1"""
        val = self._get_reg_value(reg)
        self._set_reg_value(reg, val + 1)
    
    def dec(self, reg):
        """dec 寄存器自减 1"""
        val = self._get_reg_value(reg)
        self._set_reg_value(reg, val - 1)
    
    def andop(self, dest, src):
        """and 逻辑与"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val & src_val)
    
    def orop(self, dest, src):
        """or 逻辑或"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val | src_val)
    
    def xor(self, dest, src):
        """xor 异或"""
        dest_val = self._get_reg_value(dest)
        src_val = self._get_reg_value(src) if isinstance(src, str) else src
        self._set_reg_value(dest, dest_val ^ src_val)
    
    def notop(self, dest):
        """not 按位取反"""
        val = self._get_reg_value(dest)
        size = self.registers[dest]['size']
        mask = (1 << size) - 1
        self._set_reg_value(dest, (~val) & mask)
    
    def nop(self):
        """nop 空操作"""
        pass

# 全局单例
_avm = AVM()

# 将 avm 实例暴露给用户
def avm():
    return _avm

# 暴露标准指令接口
def mov(dest, src):
    _avm.mov(dest, src)

def add(dest, src):
    _avm.add(dest, src)

def sub(dest, src):
    _avm.sub(dest, src)

def push(src):
    _avm.push(src)

def pop(dest):
    _avm.pop(dest)

def cmp(left, right):
    _avm.cmp(left, right)

def jmp(address):
    _avm.jmp(address)

def je(address):
    _avm.je(address)

def jne(address):
    _avm.jne(address)

def inc(reg):
    _avm.inc(reg)

def dec(reg):
    _avm.dec(reg)

def andop(dest, src):
    _avm.andop(dest, src)

def orop(dest, src):
    _avm.orop(dest, src)

def xorop(dest, src):
    _avm.xor(dest, src)

def notop(dest):
    _avm.notop(dest)

def nop():
    _avm.nop()

# 导出公开 API
__all__ = [
    'AVM', 'InvalidSpecification', 'avm',
    'mov', 'add', 'sub', 'push', 'pop', 'cmp',
    'jmp', 'je', 'jne', 'inc', 'dec',
    'andop', 'orop', 'xor', 'notop', 'nop'
]