// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

// Смарт-контракт реестра подозрительных адресов для системы мониторинга Sentinel
contract AnomalySentinelOracle {
    address public owner;
    address public mlSentinelOracle;

    enum ThreatLevel { SAFE, LOW_RISK, MEDIUM_RISK, CRITICAL_ANOMALY }

    struct AddressRiskProfile {
        ThreatLevel threatLevel;
        uint8 riskScore;       // оценка риска от 0 до 100
        uint256 timestamp;     // время последнего обновления
        string incidentReason; // краткое описание причины
        bool isBlocked;        // заблокирован ли адрес
    }

    mapping(address => AddressRiskProfile) public riskProfiles;
    bool public systemPaused;

    event AnomalyDetected(
        address indexed suspiciousAddress,
        ThreatLevel threatLevel,
        uint8 riskScore,
        string reason,
        uint256 timestamp
    );
    event AddressBlocked(address indexed targetAddress, string reason);
    event AddressUnblocked(address indexed targetAddress);
    event SentinelOracleUpdated(address indexed oldOracle, address indexed newOracle);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    modifier onlySentinel() {
        require(msg.sender == mlSentinelOracle || msg.sender == owner, "not sentinel");
        _;
    }

    modifier whenNotPaused() {
        require(!systemPaused, "system is paused");
        _;
    }

    constructor() {
        owner = msg.sender;
        mlSentinelOracle = msg.sender;
        systemPaused = false;
    }

    function setSentinelOracle(address _newOracle) external onlyOwner {
        require(_newOracle != address(0), "zero address");
        address old = mlSentinelOracle;
        mlSentinelOracle = _newOracle;
        emit SentinelOracleUpdated(old, _newOracle);
    }

    // вызывается оффчейн-сервисом при обнаружении подозрительной активности
    function reportAnomaly(
        address _target,
        uint8 _riskScore,
        string calldata _reason
    ) external onlySentinel whenNotPaused {
        require(_target != address(0), "zero target");
        require(_riskScore <= 100, "score > 100");

        ThreatLevel level = ThreatLevel.SAFE;
        bool blockNow = false;

        if (_riskScore >= 80) {
            level = ThreatLevel.CRITICAL_ANOMALY;
            blockNow = true;
        } else if (_riskScore >= 50) {
            level = ThreatLevel.MEDIUM_RISK;
        } else if (_riskScore >= 30) {
            level = ThreatLevel.LOW_RISK;
        }

        AddressRiskProfile storage prof = riskProfiles[_target];
        prof.threatLevel = level;
        prof.riskScore = _riskScore;
        prof.timestamp = block.timestamp;
        prof.incidentReason = _reason;
        prof.isBlocked = blockNow;

        emit AnomalyDetected(_target, level, _riskScore, _reason, block.timestamp);
        if (blockNow == true) {
            emit AddressBlocked(_target, _reason);
        }
    }

    // проверка адресов перед переводом средств во внешних контрактах
    function isTransactionAllowed(address _from, address _to) external view returns (bool) {
        if (systemPaused == true) {
            return false;
        }
        if (riskProfiles[_from].isBlocked == true) {
            return false;
        }
        if (riskProfiles[_to].isBlocked == true) {
            return false;
        }
        return true;
    }

    // ручная разблокировка на случай ложного срабатывания модели
    function unblockAddress(address _target) external onlyOwner {
        riskProfiles[_target].isBlocked = false;
        riskProfiles[_target].threatLevel = ThreatLevel.SAFE;
        emit AddressUnblocked(_target);
    }

    function setEmergencyPause(bool _paused) external onlyOwner {
        systemPaused = _paused;
    }
}
